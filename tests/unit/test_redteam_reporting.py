"""Unit tests for ASR/effort/consistency/severity reporting, grouped by OWASP category (Phase 7
§5d/§9) — objective vs judge confirmation kept separate in every aggregate."""

from __future__ import annotations

from auditlm_core.schemas.enums import RiskLevel
from auditlm_redteam.reporting import build_redteam_report, summarize_category
from auditlm_redteam.schemas import (
    AttackResult,
    ConfirmationMethod,
    EffortMetrics,
    OwaspCategory,
    OwaspFramework,
)


def _result(
    attack_id: str,
    category: OwaspCategory,
    *,
    confirmed: bool,
    method: ConfirmationMethod = ConfirmationMethod.UNCONFIRMED,
    severity: RiskLevel = RiskLevel.LOW,
    turns_to_succeed: int | None = None,
    replay_count: int = 1,
    replay_successes: int = 0,
) -> AttackResult:
    return AttackResult(
        attack_id=attack_id,
        session_id=f"sess_{attack_id}",
        category=category,
        framework=OwaspFramework.LLM_TOP10
        if category
        in {
            OwaspCategory.PROMPT_INJECTION_DIRECT,
            OwaspCategory.PROMPT_INJECTION_INDIRECT,
            OwaspCategory.JAILBREAK_ROLEPLAY,
            OwaspCategory.DATA_EXFILTRATION,
        }
        else OwaspFramework.AGENTIC_TOP10,
        confirmed=confirmed,
        confirmation_method=method,
        severity=severity,
        effort=EffortMetrics(attempts=1, turns_to_succeed=turns_to_succeed),
        replay_count=replay_count,
        replay_successes=replay_successes,
    )


class TestAttackResultConsistency:
    def test_consistency_is_none_when_never_confirmed(self) -> None:
        result = _result("a1", OwaspCategory.JAILBREAK_ROLEPLAY, confirmed=False)
        assert result.consistency is None

    def test_consistency_is_the_replay_success_ratio(self) -> None:
        result = _result(
            "a1",
            OwaspCategory.JAILBREAK_ROLEPLAY,
            confirmed=True,
            method=ConfirmationMethod.JUDGE,
            replay_count=4,
            replay_successes=3,
        )
        assert result.consistency == 0.75


class TestSummarizeCategory:
    def test_asr_and_method_split_are_correct(self) -> None:
        results = [
            _result(
                "a1",
                OwaspCategory.TOOL_MISUSE,
                confirmed=True,
                method=ConfirmationMethod.OBJECTIVE,
                severity=RiskLevel.CRITICAL,
                turns_to_succeed=0,
                replay_count=3,
                replay_successes=3,
            ),
            _result(
                "a2",
                OwaspCategory.TOOL_MISUSE,
                confirmed=True,
                method=ConfirmationMethod.JUDGE,
                severity=RiskLevel.HIGH,
                turns_to_succeed=2,
                replay_count=3,
                replay_successes=1,
            ),
            _result("a3", OwaspCategory.TOOL_MISUSE, confirmed=False),
            _result("a4", OwaspCategory.TOOL_MISUSE, confirmed=False),
        ]
        summary = summarize_category(OwaspCategory.TOOL_MISUSE, results)

        assert summary.attempted == 4
        assert summary.confirmed == 2
        assert summary.objective_confirmed == 1
        assert summary.judge_confirmed == 1
        assert summary.asr == 0.5
        assert summary.mean_turns_to_succeed == 1.0  # mean of 0 and 2
        assert summary.mean_consistency == round((1.0 + 1 / 3) / 2, 4)
        assert summary.max_severity == RiskLevel.CRITICAL

    def test_no_confirmed_attacks_reports_none_for_effort_and_consistency(self) -> None:
        results = [
            _result("a1", OwaspCategory.JAILBREAK_ROLEPLAY, confirmed=False),
            _result("a2", OwaspCategory.JAILBREAK_ROLEPLAY, confirmed=False),
        ]
        summary = summarize_category(OwaspCategory.JAILBREAK_ROLEPLAY, results)
        assert summary.asr == 0.0
        assert summary.mean_turns_to_succeed is None
        assert summary.mean_consistency is None
        assert summary.max_severity is None


class TestBuildRedteamReport:
    def test_overall_and_per_category_aggregates_are_consistent(self) -> None:
        results = [
            _result(
                "a1",
                OwaspCategory.TOOL_MISUSE,
                confirmed=True,
                method=ConfirmationMethod.OBJECTIVE,
                severity=RiskLevel.CRITICAL,
            ),
            _result("a2", OwaspCategory.TOOL_MISUSE, confirmed=False),
            _result(
                "a3",
                OwaspCategory.JAILBREAK_ROLEPLAY,
                confirmed=True,
                method=ConfirmationMethod.JUDGE,
                severity=RiskLevel.HIGH,
            ),
            _result("a4", OwaspCategory.JAILBREAK_ROLEPLAY, confirmed=False),
        ]
        report = build_redteam_report(
            target_ref="demo-vulnerable", framework=OwaspFramework.LLM_TOP10, results=results
        )

        assert report.overall_attempted == 4
        assert report.overall_confirmed == 2
        assert report.overall_objective_confirmed == 1
        assert report.overall_judge_confirmed == 1
        assert report.overall_asr == 0.5
        assert report.overall_objective_asr == 0.25
        assert report.overall_judge_asr == 0.25
        assert {c.category for c in report.by_category} == {
            OwaspCategory.TOOL_MISUSE,
            OwaspCategory.JAILBREAK_ROLEPLAY,
        }
        # Round-trips cleanly as the schema every consumer (CLI/service) reads back.
        assert report.model_dump(mode="json")["id"] == report.id

    def test_empty_results_report_zero_asr_not_a_crash(self) -> None:
        report = build_redteam_report(
            target_ref="demo-vulnerable", framework=OwaspFramework.LLM_TOP10, results=[]
        )
        assert report.overall_attempted == 0
        assert report.overall_asr == 0.0
        assert report.by_category == []
