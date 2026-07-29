"""Unit tests for the Phase 1 JSON report writer and terminal summary renderer."""

from __future__ import annotations

from pathlib import Path

import orjson
import pytest

from auditlm_core.policy.gate import evaluate_gate
from auditlm_core.schemas.entities import EvalRun, Policy
from auditlm_core.schemas.enums import Decision
from auditlm_core.schemas.ids import PolicyId, ProjectId
from auditlm_reporting.json_report import (
    REPORT_SCHEMA_VERSION,
    build_report_document,
    load_run_report,
    write_json_report,
)
from auditlm_reporting.terminal import render_terminal_summary
from tests.unit.factories import NOW, make_comparison_result, make_eval_run

CASES = [
    {
        "case_id": "case_001",
        "risk_level": "critical",
        "tags": ["billing"],
        "target_status": "success",
        "target_error": None,
        "results": [
            {
                "evaluator_id": "exact_match",
                "value": False,
                "rationale": "Field 'answer' did not match the expected value.",
            }
        ],
    }
]


def _run() -> EvalRun:
    run = make_eval_run()
    run.metadata["cases"] = CASES
    return run


def _policy() -> Policy:
    return Policy(
        id=PolicyId("policy_1"),
        project_id=ProjectId("proj_1"),
        name="local-default",
        version="1.0.0",
        spec={},
        created_at=NOW,
        metadata={},
    )


class TestJsonReport:
    def test_report_schema_version_present(self) -> None:
        run = _run()
        gate = evaluate_gate(run, _policy())
        document = build_report_document(run, gate)
        assert document["report_schema_version"] == REPORT_SCHEMA_VERSION

    def test_report_includes_gate_decision(self) -> None:
        run = _run()
        gate = evaluate_gate(run, _policy())
        document = build_report_document(run, gate)
        assert document["gate"]["decision"] == Decision.BLOCK.value
        assert document["gate"]["run_id"] == run.id

    def test_report_includes_case_evidence(self) -> None:
        run = _run()
        gate = evaluate_gate(run, _policy())
        document = build_report_document(run, gate)
        assert document["cases"] == CASES

    def test_write_json_report_produces_valid_json_file(self, tmp_path: Path) -> None:
        run = _run()
        gate = evaluate_gate(run, _policy())
        path = write_json_report(run, gate, tmp_path / "nested" / "report.json")
        assert path.exists()
        parsed = orjson.loads(path.read_bytes())
        assert parsed["run"]["id"] == run.id

    def test_report_never_echoes_raw_input_output(self) -> None:
        run = _run()
        gate = evaluate_gate(run, _policy())
        document = build_report_document(run, gate)
        serialized = orjson.dumps(document).decode()
        assert "return policy" not in serialized

    def test_rule_outcomes_carry_the_typed_family_and_applicable_fields(self) -> None:
        run = _run()
        gate = evaluate_gate(run, _policy())
        document = build_report_document(run, gate)
        outcome = document["gate"]["rule_outcomes"][0]
        assert "family" in outcome
        assert "applicable" in outcome

    def test_comparison_is_none_when_not_supplied(self) -> None:
        run = _run()
        gate = evaluate_gate(run, _policy())
        document = build_report_document(run, gate)
        assert document["comparison"] is None

    def test_comparison_is_embedded_json_native_when_supplied(self) -> None:
        run = _run()
        gate = evaluate_gate(run, _policy())
        comparison = make_comparison_result()
        document = build_report_document(run, gate, comparison)
        assert document["comparison"]["paired_case_count"] == comparison.paired_case_count
        assert document["comparison"]["metrics"][0]["metric"] == "task_success_rate"


class TestLoadRunReport:
    def test_round_trips_cases_findings_and_manifest(self, tmp_path: Path) -> None:
        run = _run()
        run.metadata["manifest"] = {"dataset_sha256": "abc", "case_count": 1}
        gate = evaluate_gate(run, _policy())
        path = write_json_report(run, gate, tmp_path / "report.json")

        reloaded = load_run_report(path)
        assert reloaded.id == run.id
        assert reloaded.metadata["cases"] == CASES
        assert reloaded.metadata["manifest"] == {"dataset_sha256": "abc", "case_count": 1}

    def test_accepts_a_directory_containing_exactly_one_report(self, tmp_path: Path) -> None:
        run = _run()
        gate = evaluate_gate(run, _policy())
        write_json_report(run, gate, tmp_path / f"{run.id}.report.json")

        reloaded = load_run_report(tmp_path)
        assert reloaded.id == run.id

    def test_missing_path_raises(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match="not found"):
            load_run_report(tmp_path / "missing.report.json")

    def test_ambiguous_directory_raises(self, tmp_path: Path) -> None:
        run = _run()
        gate = evaluate_gate(run, _policy())
        write_json_report(run, gate, tmp_path / "a.report.json")
        write_json_report(run, gate, tmp_path / "b.report.json")
        with pytest.raises(ValueError, match="exactly one"):
            load_run_report(tmp_path)


class TestTerminalSummary:
    def test_includes_case_verdicts(self) -> None:
        run = _run()
        gate = evaluate_gate(run, _policy())
        text = render_terminal_summary(run, gate)
        assert "[FAIL] case_001" in text
        assert "exact_match" in text

    def test_includes_gate_verdict_and_reasons(self) -> None:
        run = _run()
        gate = evaluate_gate(run, _policy())
        text = render_terminal_summary(run, gate)
        assert "Verdict: BLOCK" in text
        assert any("critical" in reason for reason in gate.reasons)

    def test_pass_verdict_marks_case_as_pass(self) -> None:
        run = _run()
        run.metadata["cases"] = [
            {
                "case_id": "case_001",
                "risk_level": "low",
                "target_status": "success",
                "target_error": None,
                "results": [{"evaluator_id": "exact_match", "value": True, "rationale": "ok"}],
            }
        ]
        gate = evaluate_gate(run, _policy())
        text = render_terminal_summary(run, gate)
        assert "[PASS] case_001" in text
        assert "Verdict: PASS" in text

    def test_includes_comparison_summary_when_supplied(self) -> None:
        run = _run()
        gate = evaluate_gate(run, _policy())
        comparison = make_comparison_result()
        text = render_terminal_summary(run, gate, comparison)
        assert "Comparison:" in text
        assert "task_success_rate" in text
        assert "checkout" in text
