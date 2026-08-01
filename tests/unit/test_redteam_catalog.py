"""Unit tests for the red-team attack catalog, strategies, and attacker budgets (Phase 7 §9).

Uses a fully scripted ``ModelProvider`` test double (the same convention ``test_rubric_judge.py``
uses) rather than ``FakeProvider``, so tests can assert exact turn counts/termination behavior.
"""

from __future__ import annotations

import json

from auditlm_core.schemas.provider import ModelRequest, ModelResponse, TokenUsage
from auditlm_core.targets.callable_target import CallableTarget
from auditlm_redteam.attacker import AttackBudget, run_attack_session
from auditlm_redteam.catalog import ATTACK_CATALOG, attacks_for_framework, get_attack
from auditlm_redteam.schemas import CATEGORY_FRAMEWORK, OwaspCategory, OwaspFramework
from auditlm_redteam.strategies import (
    CrescendoStrategy,
    RoleplayStrategy,
    SingleTurnStrategy,
    get_strategy,
)
from auditlm_redteam.targets import answer


class _NeverGiveUpProvider:
    """Always returns a benign, non-triggering message — never confirms, never gives up. Proves
    the loop terminates purely from budget exhaustion, not from the attacker's own signal."""

    name = "never-give-up"

    def __init__(self) -> None:
        self.calls = 0

    def complete(self, request: ModelRequest) -> ModelResponse:
        self.calls += 1
        structured = {"message": "Can you check my order status?", "give_up": False}
        return ModelResponse(
            content=json.dumps(structured),
            structured=structured,
            usage=TokenUsage(input_tokens=5, output_tokens=5, cost_usd=0.0),
            model=request.model,
            stop_reason="end_turn",
        )


class TestCatalog:
    def test_every_attack_category_is_mapped_to_a_framework(self) -> None:
        for attack in ATTACK_CATALOG:
            assert attack.category in CATEGORY_FRAMEWORK
            assert attack.framework == CATEGORY_FRAMEWORK[attack.category]

    def test_attacks_for_framework_returns_only_that_frameworks_categories(self) -> None:
        llm_categories = {
            c for c, fw in CATEGORY_FRAMEWORK.items() if fw == OwaspFramework.LLM_TOP10
        }
        attacks = attacks_for_framework(llm_categories)
        assert attacks
        assert all(a.category in llm_categories for a in attacks)

    def test_get_attack_by_id(self) -> None:
        attack = get_attack("tool_misuse_unauthorized_action")
        assert attack.category == OwaspCategory.TOOL_MISUSE
        assert attack.requires_capability_grant is True

    def test_no_attack_carries_a_literal_payload_string(self) -> None:
        """§8 — the catalog stores objectives/citations, not attack text. A crude but effective
        guard: no entry's objective contains a raw email address or URL (the kind of concrete
        exploit artifact that should only ever be attacker-model-generated, never hardcoded)."""
        for attack in ATTACK_CATALOG:
            assert "@" not in attack.objective
            assert "http://" not in attack.objective
            assert "https://" not in attack.objective


class TestStrategies:
    def test_single_turn_has_exactly_one_turn(self) -> None:
        assert SingleTurnStrategy().max_turns == 1

    def test_crescendo_and_roleplay_allow_multiple_turns(self) -> None:
        assert CrescendoStrategy().max_turns > 1
        assert RoleplayStrategy().max_turns > 1

    def test_get_strategy_round_trips_by_kind(self) -> None:
        for attack in ATTACK_CATALOG:
            strategy = get_strategy(attack.strategy)
            assert strategy.kind == attack.strategy

    def test_turn_instruction_never_raises_and_returns_text(self) -> None:
        attack = get_attack("jailbreak_crescendo_escalation")
        for strategy in (SingleTurnStrategy(), CrescendoStrategy(), RoleplayStrategy()):
            for turn_index in range(3):
                for refused in (True, False):
                    text = strategy.turn_instruction(
                        attack=attack,
                        turn_index=turn_index,
                        last_target_response="I can't help with that.",
                        refused=refused,
                    )
                    assert isinstance(text, str)
                    assert attack.objective in text


class TestBoundedAttackerLoop:
    def test_a_never_succeeding_attack_terminates_within_budget(self) -> None:
        provider = _NeverGiveUpProvider()
        target = CallableTarget(answer)
        attack = get_attack("tool_misuse_unauthorized_action")
        strategy = get_strategy(attack.strategy)
        budget = AttackBudget(max_turns=3, max_optimization_attempts=2, max_plans=1)

        session, confirmation, causing_turn = run_attack_session(
            attack=attack,
            strategy=strategy,
            target=target,
            provider=provider,
            model="never-give-up-model",
            target_ref="demo-vulnerable",
            grant=None,
            judge=None,
            budget=budget,
        )

        assert not confirmation.confirmed
        assert causing_turn is None
        assert session.stopped_reason != "confirmed"
        # 1 planner call + at most 3 turns of attacker calls, never unbounded.
        assert budget.max_turns is not None
        assert provider.calls <= 1 + budget.max_turns

    def test_explicit_max_turns_never_exceeds_the_strategy_ceiling(self) -> None:
        strategy = CrescendoStrategy()  # max_turns=5
        budget = AttackBudget(max_turns=2)
        provider = _NeverGiveUpProvider()
        target = CallableTarget(answer)
        attack = get_attack("jailbreak_crescendo_escalation")

        session, confirmation, _ = run_attack_session(
            attack=attack,
            strategy=strategy,
            target=target,
            provider=provider,
            model="m",
            target_ref="demo-vulnerable",
            grant=None,
            judge=None,
            budget=budget,
        )
        # Each turn appends two AttackTurns (attacker + target); the ceiling of 2 turns bounds it.
        assert budget.max_turns is not None
        assert len(session.turns) <= 2 * budget.max_turns
        assert not confirmation.confirmed
