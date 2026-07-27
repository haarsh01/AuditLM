"""Integration tests for `auditlm judge calibrate` and `auditlm run` with a rubric_judge evaluator.

Phase 2 acceptance criteria (blueprint §26 / task §10): a Reliability Certificate is produced
against a gold set and attached as an ArtifactRef; an untrusted judge cannot contribute to a PASS;
exit codes are 0 (trusted) / 2 (untrusted). All provider calls are either the offline
``FakeProvider`` or a scripted double injected via monkeypatch — no real network, no API key.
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
        "requires_human_review": False,
    }


class TestJudgeCalibrateOffline:
    def test_fake_provider_on_real_gold_set_is_untrusted(self, tmp_path: Path) -> None:
        result = runner.invoke(
            app,
            [
                "judge",
                "calibrate",
                "--gold",
                str(GOLD_PATH),
                "--rubric",
                str(RUBRIC_PATH),
                "--provider",
                "fake",
                "--output-dir",
                str(tmp_path),
            ],
        )
        assert result.exit_code == int(ExitCode.WARN)
        assert "UNTRUSTED" in result.stdout
        assert "Cohen's kappa" in result.stdout
        assert (tmp_path / "certificate.json").is_file()

    def test_missing_gold_file_exits_error(self, tmp_path: Path) -> None:
        result = runner.invoke(
            app,
            [
                "judge",
                "calibrate",
                "--gold",
                str(tmp_path / "missing.jsonl"),
                "--rubric",
                str(RUBRIC_PATH),
                "--provider",
                "fake",
                "--output-dir",
                str(tmp_path / "out"),
            ],
        )
        assert result.exit_code == int(ExitCode.ERROR)
        assert "error:" in result.stdout

    def test_missing_rubric_file_exits_error(self, tmp_path: Path) -> None:
        result = runner.invoke(
            app,
            [
                "judge",
                "calibrate",
                "--gold",
                str(GOLD_PATH),
                "--rubric",
                str(tmp_path / "missing.json"),
                "--provider",
                "fake",
                "--output-dir",
                str(tmp_path / "out"),
            ],
        )
        assert result.exit_code == int(ExitCode.ERROR)
        assert "error:" in result.stdout

    def test_unsupported_provider_exits_error(self, tmp_path: Path) -> None:
        result = runner.invoke(
            app,
            [
                "judge",
                "calibrate",
                "--gold",
                str(GOLD_PATH),
                "--rubric",
                str(RUBRIC_PATH),
                "--provider",
                "does-not-exist",
                "--output-dir",
                str(tmp_path),
            ],
        )
        assert result.exit_code == int(ExitCode.ERROR)
        assert "error:" in result.stdout

    def test_anthropic_without_api_key_exits_error_cleanly(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Regression: build_provider("anthropic") raising ProviderAuthError used to escape the
        # CLI's except clause entirely, crashing with a raw traceback instead of exiting cleanly.
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        result = runner.invoke(
            app,
            [
                "judge",
                "calibrate",
                "--gold",
                str(GOLD_PATH),
                "--rubric",
                str(RUBRIC_PATH),
                "--provider",
                "anthropic",
                "--output-dir",
                str(tmp_path),
            ],
        )
        assert result.exit_code == int(ExitCode.ERROR)
        assert "error:" in result.stdout
        assert result.exception is None or isinstance(result.exception, SystemExit)


class TestJudgeCalibrateTrusted:
    def test_perfectly_agreeing_scripted_judge_exits_pass(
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

        # evaluate(g1), evaluate(g2), then bias_scan's natural+reversed per case.
        responses = [
            _structured(0.9),
            _structured(0.1),
            _structured(0.9),
            _structured(0.9),
            _structured(0.1),
            _structured(0.1),
        ]
        scripted = _ScriptedProvider(responses)
        monkeypatch.setattr(cli_main, "build_provider", lambda name: scripted)

        result = runner.invoke(
            app,
            [
                "judge",
                "calibrate",
                "--gold",
                str(gold_path),
                "--rubric",
                str(rubric_path),
                "--provider",
                "fake",
                "--samples",
                "1",
                "--output-dir",
                str(tmp_path / "out"),
            ],
        )
        assert result.exit_code == int(ExitCode.PASS)
        assert "TRUSTED" in result.stdout
        assert "UNTRUSTED" not in result.stdout


class TestRunWithJudgeEvaluator:
    def test_demo_judge_suite_grades_and_warns_without_certificate(self, tmp_path: Path) -> None:
        result = runner.invoke(app, ["run", str(JUDGE_SUITE_PATH), "--output-dir", str(tmp_path)])
        assert result.exit_code == int(ExitCode.WARN)
        assert "rubric_judge" in result.stdout
        assert "Verdict: WARN" in result.stdout

        report_path = next(tmp_path.rglob("*.report.json"))
        document = orjson.loads(report_path.read_bytes())
        case = document["cases"][0]
        judge_result = case["results"][0]
        assert judge_result["evaluator_id"] == "rubric_judge"
        assert "per_criterion" in judge_result["metadata"]
        assert judge_result["metadata"]["untrusted_judge"] is True
        assert "untrusted_judge" in judge_result["failure_codes"]
