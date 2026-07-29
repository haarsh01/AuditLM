"""Server-side port of ``apps/web/lib/api/types.ts``'s ``caseVerdict``/``summarizeRun`` (ADR 0012)
— computed once at ingest time and stored as indexed ``RunRow`` columns, instead of once per page
load client-side. Operates on the raw ingested report dict (JSON-native), the same shape the
frontend derives from, so the two stay trivially in sync by inspection.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

CaseVerdict = Literal["pass", "fail", "abstained", "error"]

_ABSTENTION_CODES = frozenset({"judge_abstained", "jury_abstained"})


def case_verdict(results: list[dict[str, Any]]) -> CaseVerdict:
    if any(r.get("status") == "error" for r in results):
        return "error"
    if any(
        any(code in _ABSTENTION_CODES for code in r.get("failure_codes") or []) for r in results
    ):
        return "abstained"
    if any(r.get("value") is False for r in results):
        return "fail"
    return "pass"


@dataclass(frozen=True)
class RunAggregates:
    case_count: int
    pass_count: int
    fail_count: int
    abstained_count: int
    critical_finding_count: int
    has_comparison: bool
    has_untrusted_judge: bool
    cost_usd: float | None
    tokens: int | None


def compute_run_aggregates(document: dict[str, Any]) -> RunAggregates:
    cases = document.get("cases") or []
    verdicts = [case_verdict(c.get("results") or []) for c in cases]
    findings = document.get("findings") or []
    rule_outcomes = (document.get("gate") or {}).get("rule_outcomes") or []

    cost_usd = 0.0
    tokens = 0
    found_usage = False
    for case in cases:
        for result in case.get("results") or []:
            usage = (result.get("metadata") or {}).get("usage")
            if usage:
                found_usage = True
                cost_usd += usage.get("cost_usd") or 0.0
                tokens += (usage.get("input_tokens") or 0) + (usage.get("output_tokens") or 0)

    return RunAggregates(
        case_count=len(cases),
        pass_count=sum(1 for v in verdicts if v == "pass"),
        fail_count=sum(1 for v in verdicts if v in ("fail", "error")),
        abstained_count=sum(1 for v in verdicts if v == "abstained"),
        critical_finding_count=sum(1 for f in findings if f.get("severity") == "critical"),
        has_comparison=document.get("comparison") is not None,
        has_untrusted_judge=any(
            r.get("rule") == "no_untrusted_judge_results" and not r.get("passed")
            for r in rule_outcomes
        ),
        cost_usd=cost_usd if found_usage else None,
        tokens=tokens if found_usage else None,
    )


__all__ = ["CaseVerdict", "case_verdict", "RunAggregates", "compute_run_aggregates"]
