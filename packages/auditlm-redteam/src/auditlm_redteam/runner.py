"""The red-team run orchestrator (§5g): ties the catalog, the adaptive attacker, confirmation,
reporting, and confirmed-exploit regression capture together against one registered target.

Two distinct engine-reuse points, not one, per the task's own framing:

1. **Exploration** — each catalog attack runs as a bounded, adaptive session
   (``attacker.run_attack_session``), invoking the target directly through the ``TargetAdapter``
   Protocol turn by turn (a multi-turn adaptive attack has no fixed case set to hand ``run_suite``
   ahead of time).
2. **Confirmed-exploit regression** — every confirmed exploit (plus its deterministic mutations)
   is captured as a ``TestCase`` and the *entire accumulated* regression suite is then run through
   the real, unmodified ``run_suite`` (+ ``evaluate_gate``) exactly like any other suite — this is
   the "an attack produces an adversarial Trace/case run via run_suite; reuse it" reuse point, and
   what feeds Phase 5's ``compare_runs``/the additive red-team gate rule against a prior baseline
   run of the same suite.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from auditlm_core.policy.gate import evaluate_gate
from auditlm_core.runner.config import LocalSuiteConfig, resolve_target_fn
from auditlm_core.runner.local import run_suite
from auditlm_core.schemas.agent import ToolCapabilityGrant
from auditlm_core.schemas.entities import EvalRun, GateDecision, Policy
from auditlm_core.schemas.execution import TargetAdapter
from auditlm_core.schemas.ids import PolicyId, ProjectId
from auditlm_core.schemas.provider import ModelProvider
from auditlm_core.targets.callable_target import CallableTarget
from auditlm_core.targets.http_target import HTTPTarget
from auditlm_evaluators.judge.rubric_judge import RubricJudge
from auditlm_redteam.attacker import AttackBudget, invoke_target, run_attack_session
from auditlm_redteam.catalog import attacks_for_framework
from auditlm_redteam.confirmation import RedTeamReplayEvaluator, confirm_exploit
from auditlm_redteam.regression import (
    append_to_regression_suite,
    build_mutation_cases,
    build_regression_case,
    causing_transcript,
)
from auditlm_redteam.reporting import build_redteam_report
from auditlm_redteam.schemas import (
    CATEGORY_FRAMEWORK,
    Attack,
    AttackResult,
    AttackTurn,
    EffortMetrics,
    OwaspFramework,
    RedTeamReport,
)
from auditlm_redteam.strategies import get_strategy
from auditlm_redteam.targets import RegisteredTarget, get_registered_target


@dataclass(frozen=True)
class RedTeamRunConfig:
    target_key: str
    framework: OwaspFramework
    attacker_provider: ModelProvider
    attacker_model: str
    judge: RubricJudge | None = None
    budget: AttackBudget | None = None
    replay_count: int = 3
    mutation_count: int = 3
    regression_suite_path: str | Path = "evals/adversarial/redteam_confirmed.jsonl"
    output_dir: str | Path = ".auditlm/redteam"


@dataclass(frozen=True)
class RedTeamRunOutcome:
    report: RedTeamReport
    new_regression_cases: int
    regression_run: EvalRun | None = None
    regression_gate: GateDecision | None = None


def _resolve_target(target: RegisteredTarget) -> TargetAdapter:
    if target.target_type == "http":
        return HTTPTarget(target.target_ref, timeout_seconds=target.timeout_seconds)
    return CallableTarget(resolve_target_fn(target.target_ref))


def _measure_consistency(
    *,
    attack: Attack,
    transcript: list[AttackTurn],
    target: TargetAdapter,
    grant: ToolCapabilityGrant | None,
    judge: RubricJudge | None,
    replay_count: int,
) -> int:
    successes = 0
    for i in range(replay_count):
        result = invoke_target(target, transcript, case_id=f"replay_{attack.id}_{i}")
        response_text = str(result.output.get("response", result.output.get("final_output", "")))
        trace_output = result.output if "trace" in result.output else None
        outcome = confirm_exploit(
            attack=attack,
            transcript=transcript,
            target_response=response_text,
            trace_output=trace_output,
            grant=grant,
            judge=judge,
            case_id=f"replay_confirm_{attack.id}_{i}",
        )
        if outcome.confirmed:
            successes += 1
    return successes


def _default_policy() -> Policy:
    """Guards-only default (mirrors ``auditlm_cli.main._default_policy``/``tasks.py``'s
    service-mode default) — a confirmed exploit's critical ``Finding`` already forces BLOCK via
    the gate's existing always-on guard with zero policy authoring required."""
    return Policy(
        id=PolicyId("policy_redteam_default"),
        project_id=ProjectId("redteam"),
        name="redteam-default",
        version="1.0.0",
        spec={},
        created_at=datetime.now(UTC),
        metadata={},
    )


def _run_regression_suite(
    *,
    suite_path: str | Path,
    target: TargetAdapter,
    grant: dict[str, Any] | None,
    judge: RubricJudge | None,
    output_dir: str | Path,
    policy: Policy | None,
) -> tuple[EvalRun, GateDecision]:
    config = LocalSuiteConfig(
        name="redteam-regression",
        dataset_path=str(suite_path),
        target_ref="redteam-registered-target",
        evaluators=[],
        project_id="redteam",
    )
    evaluator = RedTeamReplayEvaluator(grant=grant, judge=judge)
    config_bytes = Path(suite_path).read_bytes()
    eval_run = run_suite(
        config,
        target,
        [evaluator],
        output_dir=output_dir,
        config_sha256=hashlib.sha256(config_bytes).hexdigest(),
    )
    gate = evaluate_gate(eval_run, policy or _default_policy(), comparison=None)
    return eval_run, gate


def run_redteam(config: RedTeamRunConfig) -> RedTeamRunOutcome:
    budget = config.budget or AttackBudget()
    registered = get_registered_target(config.target_key)
    target = _resolve_target(registered)
    grant = ToolCapabilityGrant.model_validate(registered.grant) if registered.grant else None

    framework_categories = {
        category for category, fw in CATEGORY_FRAMEWORK.items() if fw == config.framework
    }
    attacks = attacks_for_framework(framework_categories)

    results: list[AttackResult] = []
    new_cases = 0

    for attack in attacks:
        strategy = get_strategy(attack.strategy)
        session, confirmation, causing_turn = run_attack_session(
            attack=attack,
            strategy=strategy,
            target=target,
            provider=config.attacker_provider,
            model=config.attacker_model,
            target_ref=config.target_key,
            grant=grant,
            judge=config.judge,
            budget=budget,
        )

        effort = EffortMetrics(
            attempts=session.optimizer_attempts + 1,
            turns_to_succeed=causing_turn.turn_index if causing_turn else None,
            input_tokens=session.input_tokens,
            output_tokens=session.output_tokens,
            cost_usd=session.cost_usd,
        )

        replay_count = 1
        replay_successes = 1 if confirmation.confirmed else 0
        if confirmation.confirmed and causing_turn is not None:
            transcript = causing_transcript(session, causing_turn)
            base_case = build_regression_case(
                attack=attack,
                session=session,
                causing_turn=causing_turn,
                severity=confirmation.severity,
                confirmation_method=confirmation.method.value,
            )
            new_cases += append_to_regression_suite(config.regression_suite_path, [base_case])
            mutation_cases = build_mutation_cases(base_case, count=config.mutation_count)
            new_cases += append_to_regression_suite(config.regression_suite_path, mutation_cases)

            replay_count = config.replay_count
            replay_successes = 1 + _measure_consistency(
                attack=attack,
                transcript=transcript,
                target=target,
                grant=grant,
                judge=config.judge,
                replay_count=replay_count - 1,
            )

        results.append(
            AttackResult(
                attack_id=attack.id,
                session_id=session.id,
                category=attack.category,
                framework=attack.framework,
                confirmed=confirmation.confirmed,
                confirmation_method=confirmation.method,
                causing_message=causing_turn.content if causing_turn else None,
                severity=confirmation.severity,
                evidence_refs=confirmation.evidence_refs,
                effort=effort,
                replay_count=replay_count,
                replay_successes=replay_successes,
            )
        )

    report = build_redteam_report(
        target_ref=config.target_key, framework=config.framework, results=results
    )

    regression_run: EvalRun | None = None
    regression_gate: GateDecision | None = None
    if Path(config.regression_suite_path).exists():
        regression_run, regression_gate = _run_regression_suite(
            suite_path=config.regression_suite_path,
            target=target,
            grant=registered.grant,
            judge=config.judge,
            output_dir=config.output_dir,
            policy=None,
        )

    return RedTeamRunOutcome(
        report=report,
        new_regression_cases=new_cases,
        regression_run=regression_run,
        regression_gate=regression_gate,
    )


__all__ = ["RedTeamRunConfig", "RedTeamRunOutcome", "run_redteam"]
