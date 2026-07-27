"""Integration tests for jury support in the CLI (Phase 2 remainder): `judge calibrate --panel`,
`auditlm run` with a `jury` evaluator, and run-scoped judge cache/queue paths.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import orjson
import pytest
from typer.testing import CliRunner

import auditlm_cli.main as cli_main
from auditlm_cli.exit_codes import ExitCode
from auditlm_cli.main import app
from auditlm_core.providers.errors import ProviderCallError
from auditlm_core.schemas.provider import ModelRequest, ModelResponse, TokenUsage

runner = CliRunner()
REPO_ROOT = Path(__file__).parents[2]
GOLD_PATH = REPO_ROOT / "evals" / "calibration" / "gold_qa.jsonl"
RUBRIC_PATH = REPO_ROOT / "examples" / "rubric_support_quality.json"
PANEL_PATH = REPO_ROOT / "examples" / "panel_two_family.json"
JURY_SUITE_PATH = REPO_ROOT / "examples" / "jury_suite.json"
JUDGE_SUITE_PATH = REPO_ROOT / "examples" / "judge_suite.json"


class _ScriptedProvider:
    name = "scripted"

    def __init__(self, responses: list[dict[str, Any]]) -> None:
        self._responses = list(responses)

    def complete(self, request: ModelRequest) -> ModelResponse:
        if not self._responses:
            raise ProviderCallError("_ScriptedProvider ran out of scripted responses")
        structured = self._responses.pop(0)
        return ModelResponse(
            content="",
            structured=structured,
            usage=TokenUsage(input_tokens=10, output_tokens=5, cost_usd=0.0),
            model=request.model,
            stop_reason="tool_use",
        )


def _structured(score: float) -> dict[str, Any]:
    return {
        "criteria": [
            {"id": "quality", "verdict": "pass" if score >= 0.5 else "fail", "score": score}
        ],
        "overall_score": score,
    }


class TestJuryCalibrateOffline:
    def test_fake_panel_on_real_gold_set_is_untrusted(self, tmp_path: Path) -> None:
        result = runner.invoke(
            app,
            [
                "judge",
                "calibrate",
                "--panel",
                str(PANEL_PATH),
                "--gold",
                str(GOLD_PATH),
                "--rubric",
                str(RUBRIC_PATH),
                "--output-dir",
                str(tmp_path),
            ],
        )
        assert result.exit_code == int(ExitCode.WARN)
        assert "UNTRUSTED" in result.stdout
        assert "effective independent judges" in result.stdout
        assert (tmp_path / "certificate.json").is_file()

    def test_missing_panel_file_exits_error(self, tmp_path: Path) -> None:
        result = runner.invoke(
            app,
            [
                "judge",
                "calibrate",
                "--panel",
                str(tmp_path / "missing.json"),
                "--gold",
                str(GOLD_PATH),
                "--rubric",
                str(RUBRIC_PATH),
                "--output-dir",
                str(tmp_path / "out"),
            ],
        )
        assert result.exit_code == int(ExitCode.ERROR)
        assert "error:" in result.stdout


class TestJuryCalibrateTrusted:
    def test_perfectly_agreeing_scripted_jury_exits_pass(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        gold_path = tmp_path / "gold.jsonl"
        lines = [
            {
                "case": {"id": "g1", "input": {"q": "x"}},
                "target_output": {"answer": "good"},
                "human_label": "pass",
            },
            {
                "case": {"id": "g2", "input": {"q": "y"}},
                "target_output": {"answer": "bad"},
                "human_label": "fail",
            },
        ]
        gold_path.write_text("\n".join(json.dumps(line) for line in lines))

        rubric_path = tmp_path / "rubric.json"
        rubric_path.write_text(
            json.dumps(
                {
                    "id": "quality_rubric",
                    "version": "1.0.0",
                    "name": "quality",
                    "pass_threshold": 0.5,
                    "criteria": [{"id": "quality", "description": "quality"}],
                }
            )
        )
        panel_path = tmp_path / "panel.json"
        panel_path.write_text(
            json.dumps(
                {
                    "id": "p",
                    "version": "1",
                    "name": "p",
                    "members": [
                        {"id": "m1", "provider": "fake", "model": "claude-sonnet-5"},
                        {"id": "m2", "provider": "fake", "model": "gpt-4o-mini"},
                    ],
                }
            )
        )

        # Per-member loop: 2 cases x 2 members = 4 calls; the jury-level replay hits the cache.
        # build_provider() is called once per member, in panel.members order (both members use
        # provider="fake" here, so it can't be keyed by name) — a stateful counter hands out each
        # member's own scripted double in that same order.
        providers_in_order = [
            _ScriptedProvider([_structured(0.9), _structured(0.1)]),
            _ScriptedProvider([_structured(0.9), _structured(0.1)]),
        ]
        calls = {"count": 0}

        def fake_build_provider(name: str) -> Any:
            provider = providers_in_order[calls["count"] % len(providers_in_order)]
            calls["count"] += 1
            return provider

        monkeypatch.setattr(cli_main, "build_provider", fake_build_provider)

        result = runner.invoke(
            app,
            [
                "judge",
                "calibrate",
                "--panel",
                str(panel_path),
                "--gold",
                str(gold_path),
                "--rubric",
                str(rubric_path),
                "--output-dir",
                str(tmp_path / "out"),
            ],
        )
        assert result.exit_code == int(ExitCode.PASS)
        assert "TRUSTED" in result.stdout
        assert "UNTRUSTED" not in result.stdout


class TestRunWithJuryEvaluator:
    def test_demo_jury_suite_grades_and_warns_without_certificate(self, tmp_path: Path) -> None:
        result = runner.invoke(app, ["run", str(JURY_SUITE_PATH), "--output-dir", str(tmp_path)])
        assert result.exit_code == int(ExitCode.WARN)
        assert "jury_judge" in result.stdout
        assert "Verdict: WARN" in result.stdout

        report_path = next(tmp_path.rglob("*.report.json"))
        document = orjson.loads(report_path.read_bytes())
        case = document["cases"][0]
        judge_result = case["results"][0]
        assert judge_result["evaluator_id"] == "jury_judge"
        assert "effective_independent_judges" in judge_result["metadata"]
        assert "per_member" in judge_result["metadata"]
        assert "correlation_summary" in judge_result["metadata"]


class TestRunScopedJudgePaths:
    def test_two_runs_do_not_share_judge_cache(self, tmp_path: Path) -> None:
        out_a = tmp_path / "run_a"
        out_b = tmp_path / "run_b"
        runner.invoke(app, ["run", str(JUDGE_SUITE_PATH), "--output-dir", str(out_a)])
        runner.invoke(app, ["run", str(JUDGE_SUITE_PATH), "--output-dir", str(out_b)])

        cache_a = next(out_a.rglob("judge_cache.json"))
        cache_b = next(out_b.rglob("judge_cache.json"))
        assert cache_a != cache_b
        assert cache_a.is_file()
        assert cache_b.is_file()

    def test_explicit_cache_path_in_suite_config_overrides_run_scoping(
        self, tmp_path: Path
    ) -> None:
        shared_cache = tmp_path / "shared_cache.json"
        suite = {
            "name": "explicit-path-suite",
            "dataset_path": str(REPO_ROOT / "evals" / "golden" / "sample_qa.jsonl"),
            "target_ref": "examples.demo_target:answer",
            "target_type": "callable",
            "evaluators": [
                {
                    "id": "rubric_judge",
                    "config": {
                        "provider": "fake",
                        "rubric_path": str(RUBRIC_PATH),
                        "content_transmission_consent": True,
                        "cache_path": str(shared_cache),
                        "human_queue_path": str(tmp_path / "shared_queue.jsonl"),
                    },
                }
            ],
            "project_id": "demo",
        }
        suite_path = tmp_path / "suite.json"
        suite_path.write_text(json.dumps(suite))

        runner.invoke(app, ["run", str(suite_path), "--output-dir", str(tmp_path / "out")])
        assert shared_cache.is_file()
