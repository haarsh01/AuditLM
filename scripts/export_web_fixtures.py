"""Phase 6A fixture and JSON-Schema export for apps/web (see ADR 0011).

Produces two things, both from real engine code — nothing hand-typed:

1. ``schemas/generated/*.schema.json`` — JSON Schema for the report/comparison/certificate/
   annotation/policy wire models, via Pydantic ``model_json_schema()``. ``apps/web`` generates its
   TypeScript types from these.
2. ``apps/web/fixtures/**`` — real report/certificate/queue JSON produced by actually running the
   demo suites and calibration commands (never hand-authored numbers).

Run with: ``uv run python scripts/export_web_fixtures.py``
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
SCHEMA_OUT = REPO_ROOT / "schemas" / "generated"
FIXTURES_OUT = REPO_ROOT / "apps" / "web" / "fixtures"


def _run_cli(*args: str, cwd: Path = REPO_ROOT) -> None:
    result = subprocess.run(
        ["uv", "run", "auditlm", *args], cwd=cwd, capture_output=True, text=True, check=False
    )
    sys.stdout.write(result.stdout)
    sys.stderr.write(result.stderr)
    # PASS=0, WARN=2, BLOCK=3, INSUFFICIENT_EVIDENCE maps to warn/block(2/3) — 1 is the only
    # real failure (ERROR); tolerate the documented verdict exit codes like the CI smoke steps do.
    if result.returncode not in (0, 2, 3):
        raise RuntimeError(f"auditlm {' '.join(args)} failed (exit {result.returncode})")


# --- 1. JSON Schema export --------------------------------------------------------------------


def export_schemas() -> None:
    from pydantic import BaseModel

    from auditlm_core.schemas.comparison import ComparisonResult
    from auditlm_core.schemas.entities import HumanAnnotation
    from auditlm_core.schemas.judge import JudgeReliabilityCertificate
    from auditlm_core.schemas.policy_spec import PolicySpec
    from auditlm_reporting.schema import ReportDocument

    if SCHEMA_OUT.exists():
        shutil.rmtree(SCHEMA_OUT)
    SCHEMA_OUT.mkdir(parents=True)

    models: dict[str, type[BaseModel]] = {
        "report-document": ReportDocument,
        "comparison-result": ComparisonResult,
        "judge-reliability-certificate": JudgeReliabilityCertificate,
        "human-annotation": HumanAnnotation,
        "policy-spec": PolicySpec,
    }
    for name, model in models.items():
        schema = model.model_json_schema()
        (SCHEMA_OUT / f"{name}.schema.json").write_text(json.dumps(schema, indent=2) + "\n")
        print(f"wrote schemas/generated/{name}.schema.json")


# --- 2. Fixtures from real engine output ------------------------------------------------------


def _reset_fixtures() -> None:
    if FIXTURES_OUT.exists():
        shutil.rmtree(FIXTURES_OUT)
    for sub in ("runs", "comparisons", "judges", "review-queue", "policies", "evidence"):
        (FIXTURES_OUT / sub).mkdir(parents=True, exist_ok=True)


def _load_report(run_dir: Path) -> dict[str, Any]:
    candidates = sorted(run_dir.rglob("*.report.json"))
    if len(candidates) != 1:
        raise RuntimeError(f"expected exactly one report under {run_dir}, found {len(candidates)}")
    document: dict[str, Any] = json.loads(candidates[0].read_text())
    return document


def export_run_fixtures() -> None:
    from auditlm_reporting.schema import ReportDocument

    scenarios = {
        "run-local": "examples/local_suite.json",
        "run-agent": "examples/agent_suite.json",
        "run-rag": "examples/rag_suite.json",
        "run-review-queue": "examples/review_queue_demo_suite.json",
    }
    for fixture_name, suite_path in scenarios.items():
        out_dir = REPO_ROOT / "/tmp/auditlm-web-fixture-export" / fixture_name
        if out_dir.exists():
            shutil.rmtree(out_dir)
        _run_cli("run", suite_path, "--output-dir", str(out_dir))
        document = _load_report(out_dir)
        ReportDocument.model_validate(document)  # fails loudly if the wire shape ever drifts
        (FIXTURES_OUT / "runs" / f"{fixture_name}.json").write_text(json.dumps(document, indent=2))
        print(f"wrote apps/web/fixtures/runs/{fixture_name}.json (from {suite_path})")

    # Reuse the already-committed Phase 5 regression baseline/candidate reports directly — they
    # are real prior CLI output, not regenerated here, matching PROJECT_STATE.md's own record of
    # how they were produced.
    for name, src in (
        ("run-regression-baseline", "examples/runs/base"),
        ("run-regression-candidate", "examples/runs/cand"),
    ):
        document = _load_report(REPO_ROOT / src)
        ReportDocument.model_validate(document)
        (FIXTURES_OUT / "runs" / f"{name}.json").write_text(json.dumps(document, indent=2))
        print(f"wrote apps/web/fixtures/runs/{name}.json (from {src})")


def _write_noisy_report(out_dir: Path, name: str, scores: list[float]) -> Path:
    """A hand-authored run report whose boolean ``value`` is always ``True`` (so no always-on
    case-failure guard fires) but whose continuous ``normalized_score`` varies across cases — the
    scenario a power/MDE rule exists to catch. Mirrors ``tests/unit/test_cli_compare.py``'s
    ``_write_noisy_report`` exactly; the resulting comparison and gate decision below are computed
    by the real ``auditlm compare`` engine, not hand-typed."""
    out_dir.mkdir(parents=True, exist_ok=True)
    cases: list[dict[str, Any]] = [
        {
            "case_id": f"case_{i:03d}",
            "risk_level": "low",
            "tags": [],
            "target_status": "success",
            "target_error": None,
            "results": [
                {
                    "evaluator_id": "faithfulness",
                    "evaluator_version": "1.0.0",
                    "subject_id": f"case_{i:03d}",
                    "status": "success",
                    "value": True,
                    "normalized_score": score,
                    "label": "faithful",
                    "confidence": None,
                    "rationale": None,
                    "evidence_refs": [],
                    "failure_codes": [],
                    "metadata": {},
                }
            ],
        }
        for i, score in enumerate(scores)
    ]
    document = {
        "report_schema_version": "1.2.0",
        "run": {
            "id": f"run_{name}",
            "project_id": "demo",
            "suite_id": "suite_power_demo",
            "status": "succeeded",
            "started_at": "2026-01-01T00:00:00+00:00",
            "completed_at": "2026-01-01T00:00:01+00:00",
        },
        "manifest": None,
        "cases": cases,
        "findings": [],
        "comparison": None,
        "gate": {
            "id": "gate_placeholder",
            "run_id": f"run_{name}",
            "policy_id": "policy_placeholder",
            "decision": "PASS",
            "reasons": [],
            "rule_outcomes": [],
            "decided_at": "2026-01-01T00:00:01+00:00",
        },
    }
    path = out_dir / f"{name}.report.json"
    path.write_text(json.dumps(document))
    return path


def export_insufficient_evidence_fixture() -> None:
    """A run whose ``gate.decision`` is ``INSUFFICIENT_EVIDENCE`` at the top level — distinct from
    ``regression-compare.json``, where a hard regression already forces BLOCK before the power
    check can surface. Same recipe as
    ``test_underpowered_metric_maps_to_insufficient_evidence_warn_by_default``: two low-n, noisy
    but all-True comparisons paired with an aggressive ``min_power`` requirement, run through the
    real ``auditlm compare`` engine."""
    from auditlm_core.schemas.comparison import ComparisonResult
    from auditlm_reporting.schema import ReportDocument

    work_dir = REPO_ROOT / "/tmp/auditlm-web-fixture-export" / "insufficient-evidence"
    if work_dir.exists():
        shutil.rmtree(work_dir)
    baseline_report = _write_noisy_report(work_dir, "baseline", [0.90] * 6)
    candidate_report = _write_noisy_report(
        work_dir, "candidate", [0.88, 0.92, 0.89, 0.91, 0.90, 0.90]
    )
    policy_path = work_dir / "policy.json"
    policy_path.write_text(
        json.dumps(
            {
                "spec": {
                    "powerRequirements": [
                        {"id": "power_faithfulness", "metric": "faithfulness", "min_power": 0.99}
                    ]
                }
            }
        )
    )

    out_dir = work_dir / "out"
    _run_cli(
        "compare",
        "--baseline",
        str(baseline_report),
        "--candidate",
        str(candidate_report),
        "--policy",
        str(policy_path),
        "--output-dir",
        str(out_dir),
    )
    document = _load_report(out_dir)
    if document["gate"]["decision"] != "INSUFFICIENT_EVIDENCE":
        raise RuntimeError(f"expected INSUFFICIENT_EVIDENCE, got {document['gate']['decision']!r}")
    if document["comparison"] is None:
        raise RuntimeError("expected a comparison in the insufficient-evidence fixture")
    ReportDocument.model_validate(document)
    ComparisonResult.model_validate(document["comparison"])
    (FIXTURES_OUT / "runs" / "run-insufficient-evidence.json").write_text(
        json.dumps(document, indent=2)
    )
    print(
        "wrote apps/web/fixtures/runs/run-insufficient-evidence.json "
        f"(decision={document['gate']['decision']})"
    )


def export_comparison_fixture() -> None:
    from auditlm_core.schemas.comparison import ComparisonResult

    out_dir = REPO_ROOT / "/tmp/auditlm-web-fixture-export" / "compare-regression"
    if out_dir.exists():
        shutil.rmtree(out_dir)
    _run_cli(
        "compare",
        "--baseline",
        "examples/runs/base",
        "--candidate",
        "examples/runs/cand",
        "--policy",
        "examples/production_policy.yaml",
        "--output-dir",
        str(out_dir),
    )
    document = _load_report(out_dir)
    if document["comparison"] is None:
        raise RuntimeError("expected a comparison in the compare-regression fixture")
    ComparisonResult.model_validate(document["comparison"])
    (FIXTURES_OUT / "comparisons" / "regression-compare.json").write_text(
        json.dumps(document, indent=2)
    )
    print("wrote apps/web/fixtures/comparisons/regression-compare.json")


class _GoldMatchProvider:
    """A fixture-only ``ModelProvider`` test double (same pattern as ``tests/unit``'s
    ``ScriptedProvider``): parses which gold case is being graded from the candidate-answer text
    ``build_judge_prompt`` embeds verbatim, and returns a verdict that exactly matches that case's
    known human label. This produces a genuinely *computed* high-kappa certificate (real code path,
    real aggregation, real kappa arithmetic) to demonstrate the "trusted" judge state — offline,
    with no real model call, mirroring how ``FakeProvider`` itself already parses prompts by regex.
    """

    name = "gold-match-fixture-provider"

    _ANSWER_PATTERN = re.compile(r"Candidate answer:\n(.*?)\n\nReference material:", re.DOTALL)
    _CRITERIA_ID_PATTERN = re.compile(r"^- id=(\w+):", re.MULTILINE)

    def __init__(self, gold_set: list[Any]) -> None:
        self._answer_to_label = {
            gold_case.target_result.output.get("answer", "").strip(): gold_case.human_label
            for gold_case in gold_set
        }

    def complete(self, request: Any) -> Any:
        from auditlm_core.schemas.provider import ModelResponse, TokenUsage

        answer_match = self._ANSWER_PATTERN.search(request.prompt)
        answer_text = answer_match.group(1).strip() if answer_match else ""
        label = self._answer_to_label.get(answer_text, "fail")
        score = 1.0 if label == "pass" else 0.0
        criterion_ids = self._CRITERIA_ID_PATTERN.findall(request.prompt)
        structured = {
            "criteria": [
                {
                    "id": cid,
                    "verdict": label,
                    "score": score,
                    "rationale": "Matches the reference material."
                    if label == "pass"
                    else ("Contradicts or ignores the reference material."),
                    "evidence_refs": [],
                }
                for cid in criterion_ids
            ],
            "overall_score": score,
            "requires_human_review": False,
        }
        return ModelResponse(
            content="",
            structured=structured,
            usage=TokenUsage(input_tokens=40, output_tokens=20, cost_usd=0.0),
            model=request.model,
            stop_reason="tool_use",
        )


def export_judge_certificate_fixtures() -> None:
    from auditlm_core.providers.fake import FakeProvider
    from auditlm_core.schemas.judge import RubricSpec
    from auditlm_evaluators.judge.calibration import calibrate_judge, load_gold_set
    from auditlm_evaluators.judge.rubric_judge import RubricJudge

    rubric = RubricSpec.model_validate(
        json.loads((REPO_ROOT / "examples/rubric_support_quality.json").read_text())
    )
    gold_set = load_gold_set(REPO_ROOT / "evals/calibration/gold_qa.jsonl")

    untrusted_dir = REPO_ROOT / "/tmp/auditlm-web-fixture-export/judge-untrusted"
    untrusted_judge = RubricJudge(
        provider=FakeProvider(),
        rubric=rubric,
        content_transmission_consent=True,
        model="fake-judge-v1",
        cache_path=untrusted_dir / "cache.json",
        human_queue_path=untrusted_dir / "human_queue.jsonl",
    )
    untrusted_cert = calibrate_judge(
        untrusted_judge, gold_set, kappa_threshold=0.6, output_dir=untrusted_dir
    )
    (FIXTURES_OUT / "judges" / "certificate-untrusted.json").write_text(
        json.dumps(untrusted_cert.model_dump(mode="json"), indent=2)
    )
    print(
        f"wrote apps/web/fixtures/judges/certificate-untrusted.json "
        f"(kappa={untrusted_cert.cohens_kappa}, trusted={untrusted_cert.is_trusted})"
    )

    trusted_dir = REPO_ROOT / "/tmp/auditlm-web-fixture-export/judge-trusted"
    trusted_judge = RubricJudge(
        provider=_GoldMatchProvider(gold_set),
        rubric=rubric,
        content_transmission_consent=True,
        model="gold-match-fixture-v1",
        cache_path=trusted_dir / "cache.json",
        human_queue_path=trusted_dir / "human_queue.jsonl",
    )
    trusted_cert = calibrate_judge(
        trusted_judge, gold_set, kappa_threshold=0.6, output_dir=trusted_dir
    )
    if not trusted_cert.is_trusted:
        raise RuntimeError("expected the gold-match provider to produce a TRUSTED certificate")
    (FIXTURES_OUT / "judges" / "certificate-trusted.json").write_text(
        json.dumps(trusted_cert.model_dump(mode="json"), indent=2)
    )
    print(
        f"wrote apps/web/fixtures/judges/certificate-trusted.json "
        f"(kappa={trusted_cert.cohens_kappa}, trusted={trusted_cert.is_trusted})"
    )


def export_review_queue_fixture() -> None:
    queue_path = (
        REPO_ROOT
        / "/tmp/auditlm-web-fixture-export/run-review-queue/demo-review-queue/human_queue.jsonl"
    )
    entries = [json.loads(line) for line in queue_path.read_text().splitlines() if line.strip()]
    (FIXTURES_OUT / "review-queue" / "queue.json").write_text(json.dumps(entries, indent=2))
    print(f"wrote apps/web/fixtures/review-queue/queue.json ({len(entries)} entries)")


def export_policy_fixture() -> None:
    from auditlm_core.policy.dsl import load_policy

    policy = load_policy(REPO_ROOT / "examples/production_policy.yaml", project_id="demo")
    (FIXTURES_OUT / "policies" / "production-policy.json").write_text(
        json.dumps(
            {
                "id": policy.id,
                "project_id": policy.project_id,
                "name": policy.name,
                "version": policy.version,
                "spec": policy.spec,
            },
            indent=2,
        )
    )
    print("wrote apps/web/fixtures/policies/production-policy.json")


def export_case_evidence_fixtures() -> None:
    """Real ``TestCase`` + real target output (trace/contexts), keyed by case id — the join a
    Phase 6B backend will do against its artifact store to resolve a report's evidence_refs. The
    production report deliberately omits this (ADR 0006); fixtures are not production output, so
    this script produces it directly from the same demo target functions the CLI already runs."""
    from auditlm_core.datasets.loader import load_testcases

    sys.path.insert(0, str(REPO_ROOT))
    import examples.agent_target as agent_target
    import examples.rag_target as rag_target

    for suite_name, dataset_path, target_fn in (
        ("run-agent", "evals/agent/sample_agent.jsonl", agent_target.answer),
        ("run-rag", "evals/rag/sample_rag.jsonl", rag_target.answer),
    ):
        cases = load_testcases(REPO_ROOT / dataset_path)
        evidence = {
            str(case.id): {
                "test_case": case.model_dump(mode="json"),
                "target_output": target_fn(case.input),
            }
            for case in cases
        }
        (FIXTURES_OUT / "evidence" / f"{suite_name}.json").write_text(
            json.dumps(evidence, indent=2)
        )
        print(f"wrote apps/web/fixtures/evidence/{suite_name}.json ({len(evidence)} cases)")


def main() -> None:
    export_schemas()
    _reset_fixtures()
    export_run_fixtures()
    export_insufficient_evidence_fixture()
    export_comparison_fixture()
    export_judge_certificate_fixtures()
    export_review_queue_fixture()
    export_policy_fixture()
    export_case_evidence_fixtures()
    print("\ndone.")


if __name__ == "__main__":
    main()
