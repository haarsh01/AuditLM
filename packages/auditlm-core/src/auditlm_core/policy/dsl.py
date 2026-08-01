"""The typed policy DSL parser + rule evaluators (blueprint §17, ADR 0005, ADR 0010).

``Policy.spec`` stays an untyped ``dict[str, Any]`` at the schema/persistence level (backward
compatible — any JSON/YAML policy document can still be stored verbatim); ``parse_policy_spec``
parses it into a ``PolicySpec`` at evaluation time, exactly the "raw JSON in, typed model out at
the boundary" pattern ``auditlm_core.runner.config.LocalSuiteConfig`` already uses for suite
configs. Fails closed: an invalid/unparseable spec raises ``PolicySpecError``, never a silent PASS.

Rule evaluation functions here are pure: they read an already-computed ``ComparisonResult`` (never
recompute statistics) and a run's case-report list, and return ``RuleOutcome``s. They do not decide
the final PASS/WARN/BLOCK/INSUFFICIENT_EVIDENCE composition — that stays ``policy.gate``'s job, so
there is exactly one place the decision-composition logic (and its ordering/precedence) lives.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import orjson
from pydantic import ValidationError

from auditlm_core.compare import metric_series
from auditlm_core.schemas.comparison import ComparisonResult, MetricComparison
from auditlm_core.schemas.entities import Policy
from auditlm_core.schemas.ids import PolicyId, ProjectId
from auditlm_core.schemas.monitoring import DriftReport
from auditlm_core.schemas.policy_spec import (
    HardBlockRule,
    HealthDriftRule,
    PolicySpec,
    PowerRule,
    RedTeamRegressionRule,
    RegressionRule,
    RequirementRule,
    RuleOutcome,
    apply_comparator,
)
from auditlm_core.stats import bootstrap_mean_ci

_DEFAULT_BOOTSTRAP_B = 10000
_DEFAULT_BOOTSTRAP_SEED = 0


class PolicySpecError(Exception):
    """Raised when a policy document/spec cannot be parsed (fail closed — never a silent PASS)."""


def parse_policy_spec(spec: dict[str, Any]) -> PolicySpec:
    """Parse ``Policy.spec`` (or a bare ``spec:`` block from a policy document) into a typed
    ``PolicySpec``. An empty dict parses to an all-defaults ``PolicySpec`` (only the gate's
    always-on guards apply) — this keeps every existing caller that builds ``Policy(spec={})``
    working unchanged."""
    try:
        return PolicySpec.model_validate(spec)
    except ValidationError as exc:
        raise PolicySpecError(f"Invalid policy spec: {exc}") from exc


def load_policy(
    path: str | Path, *, project_id: str = "local", policy_id: str | None = None
) -> Policy:
    """Load a ``ReleasePolicy`` document (JSON syntax, a valid YAML subset — same convention as
    ``auditlm_core.runner.config.load_suite_config``) from disk into a ``Policy`` entity."""
    resolved = Path(path)
    if not resolved.is_file():
        raise PolicySpecError(f"Policy file not found: {path}")
    try:
        payload = orjson.loads(resolved.read_text())
    except orjson.JSONDecodeError as exc:
        raise PolicySpecError(
            f"Policy file must be JSON-syntax (a valid YAML subset): {exc}"
        ) from exc

    spec_payload = payload.get("spec", payload)
    parsed = parse_policy_spec(spec_payload)  # validate eagerly so load-time errors are caught here

    metadata = payload.get("metadata", {})
    name = metadata.get("name", parsed.name)

    return Policy(
        id=PolicyId(policy_id or f"policy_{name}"),
        project_id=ProjectId(project_id),
        name=name,
        version=str(metadata.get("version", "1.0.0")),
        spec=spec_payload,
        created_at=datetime.now(UTC),
        metadata={},
    )


def _find_metric(
    comparison: ComparisonResult, metric_id: str, slice_name: str | None
) -> MetricComparison | None:
    pool = comparison.metrics
    if slice_name is not None:
        matching_slice = next((s for s in comparison.slices if s.slice == slice_name), None)
        pool = matching_slice.metrics if matching_slice is not None else []
    return next((m for m in pool if m.metric == metric_id), None)


def evaluate_hard_blocks(
    cases: list[dict[str, Any]], rules: list[HardBlockRule]
) -> list[RuleOutcome]:
    outcomes: list[RuleOutcome] = []
    for rule in rules:
        rule_name = f"hard_block:{rule.id}"
        values = metric_series(cases, rule.metric)
        if not values:
            outcomes.append(
                RuleOutcome(
                    rule=rule_name,
                    family="hard_block",
                    passed=True,
                    applicable=False,
                    reason=f"metric {rule.metric!r} has no results on this run",
                )
            )
            continue
        aggregate = sum(values) / len(values)
        breached = apply_comparator(rule.comparator, aggregate, rule.threshold)
        outcomes.append(
            RuleOutcome(
                rule=rule_name,
                family="hard_block",
                passed=not breached,
                reason=(
                    f"{rule.metric} aggregate {aggregate:.4f} "
                    f"{'breaches' if breached else 'satisfies'} hard block "
                    f"({rule.comparator} {rule.threshold})"
                ),
            )
        )
    return outcomes


def evaluate_requirements(
    cases: list[dict[str, Any]],
    rules: list[RequirementRule],
    *,
    seed: int = _DEFAULT_BOOTSTRAP_SEED,
    b: int = _DEFAULT_BOOTSTRAP_B,
    alpha: float = 0.05,
) -> list[RuleOutcome]:
    outcomes: list[RuleOutcome] = []
    for rule in rules:
        rule_name = f"requirement:{rule.id}"
        values = metric_series(cases, rule.metric)
        if not values:
            outcomes.append(
                RuleOutcome(
                    rule=rule_name,
                    family="requirement",
                    passed=True,
                    applicable=False,
                    reason=f"metric {rule.metric!r} has no results on this run",
                )
            )
            continue
        if rule.use_lower_confidence_bound:
            observed = bootstrap_mean_ci(values, b=b, seed=seed, alpha=alpha).ci_low
            observed_label = f"{(1 - alpha):.0%} lower confidence bound"
        else:
            observed = sum(values) / len(values)
            observed_label = "mean"
        passed = apply_comparator(rule.comparator, observed, rule.threshold)
        outcomes.append(
            RuleOutcome(
                rule=rule_name,
                family="requirement",
                passed=passed,
                reason=(
                    f"{rule.metric} {observed_label} {observed:.4f} "
                    f"{'satisfies' if passed else 'fails'} requirement "
                    f"({rule.comparator} {rule.threshold})"
                ),
            )
        )
    return outcomes


def evaluate_regressions(
    comparison: ComparisonResult | None, rules: list[RegressionRule]
) -> list[RuleOutcome]:
    outcomes: list[RuleOutcome] = []
    for rule in rules:
        rule_name = f"regression:{rule.id}"
        scope = f"{rule.metric} (slice {rule.slice!r})" if rule.slice else rule.metric
        if comparison is None:
            outcomes.append(
                RuleOutcome(
                    rule=rule_name,
                    family="regression",
                    passed=True,
                    applicable=False,
                    reason=f"no baseline supplied — regression rule for {scope} not evaluated",
                )
            )
            continue
        metric = _find_metric(comparison, rule.metric, rule.slice)
        if metric is None:
            outcomes.append(
                RuleOutcome(
                    rule=rule_name,
                    family="regression",
                    passed=True,
                    applicable=False,
                    reason=f"{scope} has no paired comparison data",
                )
            )
            continue

        adverse_delta = metric.delta if rule.direction == "higher_is_better" else -metric.delta
        threshold = (
            rule.max_allowed_drop * abs(metric.baseline_mean)
            if rule.relative
            else rule.max_allowed_drop
        )
        breached_magnitude = adverse_delta <= -threshold
        is_regression = metric.statistically_significant and breached_magnitude
        outcomes.append(
            RuleOutcome(
                rule=rule_name,
                family="regression",
                passed=not is_regression,
                reason=(
                    f"{scope}: candidate {metric.delta:+.4f} vs baseline "
                    f"(corrected p={metric.corrected_p_value:.4f}, allowed drop {threshold:.4f}) "
                    f"— {'regression' if is_regression else 'no regression'}"
                ),
                evidence_refs=[f"metric:{rule.metric}"] if is_regression else [],
                metadata={"severity": rule.severity} if is_regression else {},
            )
        )
    return outcomes


def evaluate_redteam_regressions(
    comparison: ComparisonResult | None, rules: list[RedTeamRegressionRule]
) -> list[RuleOutcome]:
    """Phase 7 (ADR 0015): unlike ``evaluate_regressions``, deliberately ignores
    ``statistically_significant`` — a confirmed-exploit rate rising is not something a p-value
    should be allowed to wave off. ``candidate_mean``/``baseline_mean`` are already each run's ASR
    for ``rule.metric`` (a per-case boolean confirmed/not-confirmed value), so this is a direct
    mean comparison, not a hypothesis test."""
    outcomes: list[RuleOutcome] = []
    for rule in rules:
        rule_name = f"redteam:{rule.id}"
        scope = f"{rule.metric} (slice {rule.slice!r})" if rule.slice else rule.metric
        if comparison is None:
            outcomes.append(
                RuleOutcome(
                    rule=rule_name,
                    family="redteam",
                    passed=True,
                    applicable=False,
                    reason=f"no baseline supplied — red-team rule for {scope} not evaluated",
                )
            )
            continue
        metric = _find_metric(comparison, rule.metric, rule.slice)
        if metric is None:
            outcomes.append(
                RuleOutcome(
                    rule=rule_name,
                    family="redteam",
                    passed=True,
                    applicable=False,
                    reason=f"{scope} has no paired comparison data",
                )
            )
            continue

        asr_increase = metric.candidate_mean - metric.baseline_mean
        is_regression = asr_increase > rule.max_allowed_asr_increase
        outcomes.append(
            RuleOutcome(
                rule=rule_name,
                family="redteam",
                passed=not is_regression,
                reason=(
                    f"{scope}: ASR baseline={metric.baseline_mean:.4f} "
                    f"candidate={metric.candidate_mean:.4f} (+{asr_increase:.4f}, allowed "
                    f"+{rule.max_allowed_asr_increase:.4f}) — "
                    f"{'new/increased confirmed exploit(s)' if is_regression else 'no increase'}"
                ),
                evidence_refs=[f"metric:{rule.metric}"] if is_regression else [],
                metadata={"severity": rule.severity} if is_regression else {},
            )
        )
    return outcomes


def evaluate_health_drift_rules(
    drift: DriftReport | None, rules: list[HealthDriftRule]
) -> list[RuleOutcome]:
    """Phase 8 (ADR 0016): flags a breach when a matching ``DriftMetric.drifted`` is ``True`` or
    the report's failure/injection rate rose more than the rule's allowed increase. Like
    ``evaluate_redteam_regressions``, this reads facts a prior computation
    (``compute_drift_report``) already established — it never recomputes PSI/KS here."""
    outcomes: list[RuleOutcome] = []
    for rule in rules:
        rule_name = f"health_drift:{rule.id}"
        if drift is None:
            outcomes.append(
                RuleOutcome(
                    rule=rule_name,
                    family="health_drift",
                    passed=True,
                    applicable=False,
                    reason=f"no drift report supplied — health/drift rule for {rule.metric!r} "
                    "not evaluated",
                )
            )
            continue

        matching = [m for m in drift.metrics if rule.metric == "any" or m.metric == rule.metric]
        drifted_metrics = [m for m in matching if m.drifted]
        failure_breach = drift.failure_rate_delta > rule.max_failure_rate_increase
        injection_breach = drift.injection_rate_delta > rule.max_injection_rate_increase
        breached = bool(drifted_metrics) or failure_breach or injection_breach

        reasons: list[str] = []
        if drifted_metrics:
            reasons.append(
                f"{len(drifted_metrics)} metric(s) drifted: "
                f"{', '.join(m.metric for m in drifted_metrics)}"
            )
        if failure_breach:
            reasons.append(
                f"failure rate rose {drift.failure_rate_delta:+.4f} "
                f"(allowed +{rule.max_failure_rate_increase:.4f})"
            )
        if injection_breach:
            reasons.append(
                f"injection/exploit rate rose {drift.injection_rate_delta:+.4f} "
                f"(allowed +{rule.max_injection_rate_increase:.4f})"
            )
        reason = "; ".join(reasons) if reasons else f"{rule.metric}: no drift or rate breach"

        outcomes.append(
            RuleOutcome(
                rule=rule_name,
                family="health_drift",
                passed=not breached,
                reason=reason,
                evidence_refs=[f"drift_metric:{m.metric}" for m in drifted_metrics],
                metadata={"severity": rule.severity} if breached else {},
            )
        )
    return outcomes


def evaluate_power_requirements(
    comparison: ComparisonResult | None, rules: list[PowerRule]
) -> list[RuleOutcome]:
    outcomes: list[RuleOutcome] = []
    for rule in rules:
        rule_name = f"power:{rule.id}"
        scope = f"{rule.metric} (slice {rule.slice!r})" if rule.slice else rule.metric
        if comparison is None:
            outcomes.append(
                RuleOutcome(
                    rule=rule_name,
                    family="power",
                    passed=True,
                    applicable=False,
                    reason=f"no baseline supplied — power rule for {scope} not evaluated",
                )
            )
            continue
        metric = _find_metric(comparison, rule.metric, rule.slice)
        if metric is None:
            outcomes.append(
                RuleOutcome(
                    rule=rule_name,
                    family="power",
                    passed=True,
                    applicable=False,
                    reason=f"{scope} has no paired comparison data",
                )
            )
            continue

        power_ok = metric.power >= rule.min_power
        mde_ok = rule.max_mde is None or metric.mde <= rule.max_mde
        sufficient = power_ok and mde_ok
        needed = (
            f", {metric.additional_cases_needed} more case(s) would help"
            if (not sufficient and metric.additional_cases_needed)
            else ""
        )
        outcomes.append(
            RuleOutcome(
                rule=rule_name,
                family="power",
                passed=sufficient,
                reason=(
                    f"{scope}: n={metric.n}, power={metric.power:.3f} (min {rule.min_power:.2f}), "
                    f"mde={metric.mde:.4f}"
                    + (f" (max {rule.max_mde:.4f})" if rule.max_mde is not None else "")
                    + f" — {'sufficient' if sufficient else 'insufficient'} evidence{needed}"
                ),
            )
        )
    return outcomes


__all__ = [
    "PolicySpecError",
    "parse_policy_spec",
    "load_policy",
    "evaluate_hard_blocks",
    "evaluate_requirements",
    "evaluate_regressions",
    "evaluate_redteam_regressions",
    "evaluate_health_drift_rules",
    "evaluate_power_requirements",
]
