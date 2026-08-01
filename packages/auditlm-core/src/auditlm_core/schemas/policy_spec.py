"""The typed policy DSL (blueprint §17.2, ADR 0005, ADR 0010) — types ``Policy.spec``.

``Policy.spec`` itself stays ``dict[str, Any]`` (unchanged, backward-compatible: any JSON/YAML
policy document can still be stored verbatim). ``auditlm_core.policy.dsl.parse_policy_spec``
parses that dict into a ``PolicySpec`` at evaluation time — the same "raw JSON in, typed model out
at the boundary" pattern ``auditlm_core.runner.config.LocalSuiteConfig`` already uses for suite
configs.

Field aliases match the blueprint §17.2 YAML shape verbatim (``hardBlocks``, ``minimumCases``, …)
so a policy document can be authored exactly as the blueprint illustrates it; Python code uses the
snake_case names via ``populate_by_name``.

Rule families are **typed, structured fields**, not the blueprint's free-text expression strings
(``finding.severity in ["critical"]``). This is a deliberate, scoped simplification — seeded
directly in ADR 0005's own "alternatives considered" (a general expression/scripting language was
rejected for the MVP) and kept in Phase 5 to avoid building and safely sandboxing a second, embedded
expression language. See ADR 0010.
"""

from __future__ import annotations

import operator
from collections.abc import Callable
from typing import Any, Literal

from pydantic import ConfigDict, Field

from auditlm_core.schemas.base import AuditLMModel

Comparator = Literal[">", ">=", "<", "<=", "==", "!="]

_COMPARATORS: dict[Comparator, Callable[[float, float], bool]] = {
    ">": operator.gt,
    ">=": operator.ge,
    "<": operator.lt,
    "<=": operator.le,
    "==": operator.eq,
    "!=": operator.ne,
}


def apply_comparator(comparator: Comparator, value: float, threshold: float) -> bool:
    return _COMPARATORS[comparator](value, threshold)


class HardBlockRule(AuditLMModel):
    """Unconditional BLOCK if ``metric``'s aggregate value crosses ``threshold`` — evaluated
    against the candidate (or single) run alone, regardless of statistical significance. For the
    always-critical cases already covered unconditionally (any critical ``Finding``, an untrusted
    judge, excessive abstention), see the gate's always-on guards; this rule family is for
    policy-specific absolute metric ceilings/floors (e.g. ``secret_leakage_rate > 0``)."""

    id: str
    metric: str
    comparator: Comparator
    threshold: float
    description: str = ""


class RequirementRule(AuditLMModel):
    """An absolute requirement on the run under test: ``metric``'s mean (or, when
    ``use_lower_confidence_bound``, the bootstrap lower confidence bound of its mean) must satisfy
    ``comparator threshold``. Applies with or without a baseline."""

    id: str
    metric: str
    comparator: Comparator
    threshold: float
    use_lower_confidence_bound: bool = False
    description: str = ""


class RegressionRule(AuditLMModel):
    """Candidate must not fall more than ``max_allowed_drop`` below baseline on ``metric``,
    **requiring both statistical and practical significance** (§0/§1): a corrected p-value below
    the comparison's ``alpha`` AND a drop at least as large as ``max_allowed_drop``. N/A (no
    baseline) when no ``ComparisonResult`` is supplied to the gate.

    ``direction`` says which way is "worse": ``higher_is_better`` (default; e.g. task_success_rate)
    reads a drop as ``candidate - baseline <= -max_allowed_drop``; ``lower_is_better`` (e.g. cost,
    latency) reads it as ``candidate - baseline >= max_allowed_drop``. ``relative``, when set,
    interprets ``max_allowed_drop`` as a fraction of the baseline value rather than an absolute
    delta (the blueprint's ``relativeChange`` shape). ``slice``, when set, checks that tag's
    per-slice comparison instead of the overall metric — so a regression confined to one risk
    slice can't hide behind an unaffected aggregate mean.
    """

    id: str
    metric: str
    max_allowed_drop: float
    direction: Literal["higher_is_better", "lower_is_better"] = "higher_is_better"
    relative: bool = False
    severity: Literal["warn", "block"] = "warn"
    slice: str | None = None
    description: str = ""


class RedTeamRegressionRule(AuditLMModel):
    """Phase 7 (ADR 0015): a confirmed-exploit metric must not rise vs baseline. Deliberately
    **not** ``RegressionRule`` reused with a direction flag: a security exploit's significance
    isn't statistical — one new reproducible exploit matters regardless of p-value/power, so this
    rule compares ``candidate_mean``/``baseline_mean`` directly (both already the metric's
    per-case-boolean mean, i.e. the run's ASR for that metric) with no significance test gating it.
    ``max_allowed_asr_increase`` defaults to ``0.0``: any rise at all (including a brand-new
    confirmed exploit on a case that was clean at baseline, the common case) fails the rule. N/A
    (no baseline) when no ``ComparisonResult`` is supplied to the gate — identical convention to
    ``RegressionRule``/``PowerRule``."""

    id: str
    metric: str
    max_allowed_asr_increase: float = 0.0
    severity: Literal["warn", "block"] = "block"
    slice: str | None = None
    description: str = ""


class HealthDriftRule(AuditLMModel):
    """Phase 8 (ADR 0016): flags a production health/rollback signal from a computed
    ``DriftReport``. Deliberately reuses ``DriftMetric.drifted`` — already computed from fixed,
    documented PSI/KS thresholds (``auditlm_core.schemas.monitoring``) — rather than re-deriving
    significance here, mirroring ``RedTeamRegressionRule``'s "the stats already happened
    upstream" design. ``metric="any"`` (default) matches every ``DriftMetric`` in the report; a
    named metric (an evaluator id) matches only that one. N/A (no breach) when no ``DriftReport``
    is supplied to the gate — identical convention to ``RegressionRule``/``PowerRule``."""

    id: str
    metric: str = "any"
    max_failure_rate_increase: float = 0.05
    max_injection_rate_increase: float = 0.02
    severity: Literal["warn", "block"] = "block"
    description: str = ""


class PowerRule(AuditLMModel):
    """The Phase 5 differentiator: ``metric`` (overall, or restricted to one ``slice``) must have
    been measured with at least ``min_power`` (against a conventional small real effect — see
    ``auditlm_core.compare``) and, if set, an MDE no larger than ``max_mde`` — otherwise the gate
    resolves to ``INSUFFICIENT_EVIDENCE`` rather than PASS. Scoping a rule to a specific ``slice``
    is how a thin/high-risk slice's evidence gap can't be hidden behind a well-powered aggregate
    (blueprint §26 Phase 5, "severe slice failure cannot be hidden by aggregate mean"). N/A (no
    baseline) when no ``ComparisonResult`` is supplied to the gate."""

    id: str
    metric: str
    min_power: float = 0.8
    max_mde: float | None = None
    slice: str | None = None
    description: str = ""


class PolicySpec(AuditLMModel):
    """A ``ReleasePolicy`` document (blueprint §17.2). See the module docstring for the
    typed-vs-free-text-expression rule-family design choice."""

    model_config = ConfigDict(populate_by_name=True)

    api_version: str = Field(default="auditlm.dev/v1alpha1", alias="apiVersion")
    kind: Literal["ReleasePolicy"] = "ReleasePolicy"
    name: str = "unnamed-policy"
    confidence_level: float = Field(
        default=0.95,
        alias="confidenceLevel",
        description=(
            "1 - alpha for this policy's own requirement lower-confidence-bound checks "
            "(auditlm_core.policy.dsl.evaluate_requirements). Comparison significance for "
            "regressions/power rules instead uses whatever alpha the comparison itself was "
            "computed with (auditlm compare's own --alpha), since that comparison may be shared "
            "across several policies."
        ),
    )
    minimum_cases: int = Field(default=0, alias="minimumCases")
    max_abstention_rate: float = 0.34
    block_abstention_rate: float = 0.5
    insufficient_evidence_severity: Literal["warn", "block"] = "warn"
    hard_blocks: list[HardBlockRule] = Field(default_factory=list, alias="hardBlocks")
    requirements: list[RequirementRule] = Field(default_factory=list)
    regressions: list[RegressionRule] = Field(default_factory=list)
    power_requirements: list[PowerRule] = Field(default_factory=list, alias="powerRequirements")
    redteam_regressions: list[RedTeamRegressionRule] = Field(
        default_factory=list, alias="redteamRegressions"
    )
    health_drift_rules: list[HealthDriftRule] = Field(
        default_factory=list, alias="healthDriftRules"
    )


class RuleOutcome(AuditLMModel):
    """One rule's evaluated outcome — persisted regardless of whether it changed the final
    decision (blueprint §17.3 step 9, "persist all rule outcomes, not only the final decision")."""

    rule: str
    family: Literal[
        "guard", "hard_block", "requirement", "regression", "power", "redteam", "health_drift"
    ]
    passed: bool
    applicable: bool = True
    reason: str = ""
    evidence_refs: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


__all__ = [
    "Comparator",
    "apply_comparator",
    "HardBlockRule",
    "RequirementRule",
    "RegressionRule",
    "PowerRule",
    "RedTeamRegressionRule",
    "HealthDriftRule",
    "PolicySpec",
    "RuleOutcome",
]
