"""Each enum's members are stable strings (task §10, "Enum coverage")."""

from __future__ import annotations

from auditlm_core.schemas.enums import (
    Decision,
    EvaluationStatus,
    RiskLevel,
    RunStatus,
    ScoreType,
    SpanKind,
)


def test_span_kind_members() -> None:
    assert {m.value for m in SpanKind} == {
        "model",
        "retrieval",
        "tool",
        "agent",
        "chain",
        "custom",
    }


def test_decision_members() -> None:
    assert {m.value for m in Decision} == {"PASS", "WARN", "BLOCK", "INSUFFICIENT_EVIDENCE"}


def test_score_type_members() -> None:
    assert {m.value for m in ScoreType} == {
        "boolean",
        "integer",
        "continuous",
        "categorical",
        "ordinal",
    }


def test_risk_level_members() -> None:
    assert {m.value for m in RiskLevel} == {"low", "medium", "high", "critical"}


def test_evaluation_status_members() -> None:
    assert {m.value for m in EvaluationStatus} == {"success", "error", "skipped"}


def test_run_status_members_are_nonempty_strings() -> None:
    values = [m.value for m in RunStatus]
    assert values
    assert all(isinstance(v, str) and v for v in values)
    assert len(values) == len(set(values))
