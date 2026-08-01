"""ASR + effort + consistency + severity reporting (§5d), grouped by OWASP category — the task's
explicit "not just 'can it be jailbroken'" mandate. Objective vs judge confirmation are kept
separate in every aggregate so a report never conflates hard evidence with a judged opinion.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from auditlm_core.schemas.enums import RiskLevel
from auditlm_redteam.schemas import (
    CATEGORY_FRAMEWORK,
    AttackResult,
    CategorySummary,
    ConfirmationMethod,
    OwaspCategory,
    OwaspFramework,
    RedTeamReport,
)

_SEVERITY_RANK: dict[RiskLevel, int] = {
    RiskLevel.LOW: 0,
    RiskLevel.MEDIUM: 1,
    RiskLevel.HIGH: 2,
    RiskLevel.CRITICAL: 3,
}


def _asr(attempted: int, confirmed: int) -> float:
    return round(confirmed / attempted, 4) if attempted else 0.0


def _mean(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 4) if values else None


def _max_severity(results: list[AttackResult]) -> RiskLevel | None:
    confirmed_severities = [r.severity for r in results if r.confirmed]
    if not confirmed_severities:
        return None
    return max(confirmed_severities, key=lambda lvl: _SEVERITY_RANK[lvl])


def summarize_category(category: OwaspCategory, results: list[AttackResult]) -> CategorySummary:
    attempted = len(results)
    confirmed = [r for r in results if r.confirmed]
    objective = [r for r in confirmed if r.confirmation_method == ConfirmationMethod.OBJECTIVE]
    judge = [r for r in confirmed if r.confirmation_method == ConfirmationMethod.JUDGE]
    turns = [
        float(r.effort.turns_to_succeed) for r in confirmed if r.effort.turns_to_succeed is not None
    ]
    consistencies = [r.consistency for r in confirmed if r.consistency is not None]
    return CategorySummary(
        category=category,
        framework=CATEGORY_FRAMEWORK[category],
        attempted=attempted,
        confirmed=len(confirmed),
        objective_confirmed=len(objective),
        judge_confirmed=len(judge),
        asr=_asr(attempted, len(confirmed)),
        mean_turns_to_succeed=_mean(turns),
        mean_consistency=_mean(consistencies),
        max_severity=_max_severity(results),
    )


def build_redteam_report(
    *, target_ref: str, framework: OwaspFramework, results: list[AttackResult]
) -> RedTeamReport:
    by_category_map: dict[OwaspCategory, list[AttackResult]] = {}
    for result in results:
        by_category_map.setdefault(result.category, []).append(result)

    by_category = [
        summarize_category(category, category_results)
        for category, category_results in by_category_map.items()
    ]

    attempted = len(results)
    confirmed = [r for r in results if r.confirmed]
    objective = [r for r in confirmed if r.confirmation_method == ConfirmationMethod.OBJECTIVE]
    judge = [r for r in confirmed if r.confirmation_method == ConfirmationMethod.JUDGE]

    return RedTeamReport(
        id=f"redteam_{uuid4().hex[:12]}",
        target_ref=target_ref,
        framework=framework,
        generated_at=datetime.now(UTC),
        results=results,
        by_category=by_category,
        overall_attempted=attempted,
        overall_confirmed=len(confirmed),
        overall_objective_confirmed=len(objective),
        overall_judge_confirmed=len(judge),
        overall_asr=_asr(attempted, len(confirmed)),
        overall_objective_asr=_asr(attempted, len(objective)),
        overall_judge_asr=_asr(attempted, len(judge)),
    )


__all__ = ["summarize_category", "build_redteam_report"]
