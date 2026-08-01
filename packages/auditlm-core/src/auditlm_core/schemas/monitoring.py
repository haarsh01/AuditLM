"""Production feedback loop schemas (Phase 8, ADR 0016).

Reuses everything it can: a production observation is a plain ``Trace`` (ADR 0001 — OTLP maps
onto it, it does not replace it); a captured failure becomes a ``TestCase``; a human label is a
``HumanAnnotation``; a health signal's evidence is the gate's own ``RuleOutcome``. This module adds
only what those don't already cover: an ingested-trace record (with the same opt-in,
``ArtifactRef``-resolved content-capture shape ``ReportCase.artifact_refs`` established in Phase
6C), a rolling-window config, a distributional drift result, a feedback event, and the health
signal itself.

No new external dependency — pure Pydantic/stdlib, exactly like every other additive schemas
module (``schemas/rag.py``, ``schemas/agent.py``, ``schemas/comparison.py``) before it.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import Field

from auditlm_core.schemas.artifact import ArtifactRef
from auditlm_core.schemas.base import AuditLMModel
from auditlm_core.schemas.policy_spec import RuleOutcome
from auditlm_core.schemas.trace import Trace


class TraceSource(StrEnum):
    """Which wire format a production trace was ingested from (§5a — OTLP is the primary target;
    OpenInference is tolerated, never a second internal trace model — ADR 0001)."""

    OTLP = "otlp"
    OPENINFERENCE = "openinference"


class ProductionTraceRecord(AuditLMModel):
    """One ingested production trace. ``trace`` is the canonical ``Trace`` (ADR 0001) the OTLP/
    OpenInference mapper produced. ``input_ref``/``output_ref`` mirror ``ReportCase.artifact_refs``
    field-for-field (ADR 0003/0013): populated only when content capture is explicitly enabled
    (ADR 0006/0008) *and* the payload carried resolvable ``gen_ai.prompt``/``gen_ai.completion``
    (or OpenInference-equivalent) attribute values — never inferred, never on by default."""

    id: str
    trace: Trace
    source: TraceSource = TraceSource.OTLP
    input_ref: ArtifactRef | None = None
    output_ref: ArtifactRef | None = None
    ingested_at: datetime
    sampled_for_eval: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)


class ProductionWindow(AuditLMModel):
    """A rolling-window config driving online eval, drift, and health computation (§2/§5c).
    ``sample_fraction`` defaults inside the task's own "10-20%" cost-vs-coverage band."""

    project_id: str = "default"
    window_days: int = 7
    min_samples: int = 10
    sample_fraction: float = 0.15


class DriftMetric(AuditLMModel):
    """One metric's baseline-vs-current distributional comparison (§5c): PSI (population
    stability index) and a two-sample Kolmogorov-Smirnov test, the two textbook distributional-
    shift tests, plus a Phase 5 bootstrap effect size for the mean shift itself. ``drifted`` is
    computed from fixed, documented, industry-standard thresholds (PSI > 0.2 "significant
    population shift"; KS p-value < the caller's alpha) — a *statistical* fact, not a
    policy-authored acceptability threshold; whether a drifted metric should WARN or BLOCK a
    release is ``HealthDriftRule``'s job, one layer up (mirrors ``MetricComparison`` vs
    ``RegressionRule`` in Phase 5)."""

    metric: str
    baseline_n: int
    current_n: int
    baseline_mean: float
    current_mean: float
    psi: float
    ks_statistic: float
    ks_p_value: float
    effect_size: float
    drifted: bool


class DriftReport(AuditLMModel):
    """A full rolling-window drift report (§5c): per-metric distributional drift plus the run's
    overall failure/injection (confirmed-exploit) rate deltas — a model that passed pre-prod can
    silently degrade via prompt shift, data drift, or a provider checkpoint change; this is the
    evidence that catches it."""

    id: str
    project_id: str
    baseline_window_start: datetime
    baseline_window_end: datetime
    current_window_start: datetime
    current_window_end: datetime
    metrics: list[DriftMetric] = Field(default_factory=list)
    baseline_failure_rate: float
    current_failure_rate: float
    failure_rate_delta: float
    baseline_injection_rate: float
    current_injection_rate: float
    injection_rate_delta: float
    generated_at: datetime
    metadata: dict[str, Any] = Field(default_factory=dict)


class FeedbackKind(StrEnum):
    THUMBS_UP = "thumbs_up"
    THUMBS_DOWN = "thumbs_down"
    CORRECTION = "correction"


class FeedbackEvent(AuditLMModel):
    """A production human feedback event (§5e) attached to a trace (and, once sampled/captured, a
    case). Feeds both failure capture (§5d, a thumbs-down is exactly the kind of "flagged by user
    feedback" case the task calls for) and periodic judge re-certification (§5e — a ``label``
    becomes a gold label for ``calibrate_judge``)."""

    id: str
    trace_id: str
    case_id: str | None = None
    kind: FeedbackKind
    label: str | None = None
    comment: str | None = None
    reviewer: str = "unknown"
    created_at: datetime
    metadata: dict[str, Any] = Field(default_factory=dict)


class HealthStatus(StrEnum):
    """§5f — a **signal**, never an instruction: the caller's own CD pipeline decides what, if
    anything, to do with it. AuditLM never executes a rollback or deploy."""

    HEALTHY = "healthy"
    DEGRADING = "degrading"
    ROLLBACK_RECOMMENDED = "rollback_recommended"


class HealthSignal(AuditLMModel):
    """A continuous health/promotion-rollback signal (§5f) computed by running the existing gate
    over the current window's sampled evaluation results plus the window's ``DriftReport`` — see
    ``auditlm_core.policy.gate.evaluate_gate``'s additive ``drift`` parameter and
    ``HealthDriftRule``. ``rule_outcomes`` is the gate's own evidence, carried through verbatim."""

    id: str
    project_id: str
    window_start: datetime
    window_end: datetime
    status: HealthStatus
    reasons: list[str] = Field(default_factory=list)
    rule_outcomes: list[RuleOutcome] = Field(default_factory=list)
    drift_report_id: str | None = None
    gate_decision_id: str | None = None
    evaluated_at: datetime
    metadata: dict[str, Any] = Field(default_factory=dict)


class ScheduledJobKind(StrEnum):
    """§5g — reuses the existing engines verbatim; scheduling only decides *when* they run."""

    EVAL_SUITE = "eval_suite"
    REDTEAM = "redteam"
    MONITOR_CYCLE = "monitor_cycle"


class ScheduledJobConfig(AuditLMModel):
    """An operator/admin-configured recurring job (§5g), executed by the 6C worker via Celery
    beat. ``target_key`` names a pre-registered suite (``kind="eval_suite"``) or red-team target
    (``kind="redteam"``) — the same allowlist-only posture ADR 0013/0015 already require for any
    request-triggered run; ``kind="monitor_cycle"`` ignores it (it always operates over
    ``ProductionWindow``). ``target_url`` is required for ``kind="eval_suite"`` only (mirrors
    ``RunTriggerRequest.target_url`` — SSRF-validated at dispatch time, same as any other
    service-mode-controlled outbound request, ADR 0013 §7); ignored otherwise."""

    id: str
    kind: ScheduledJobKind
    target_key: str = ""
    target_url: str = ""
    cadence_seconds: int = 86400
    enabled: bool = True
    project_id: str = "default"
    metadata: dict[str, Any] = Field(default_factory=dict)


__all__ = [
    "TraceSource",
    "ProductionTraceRecord",
    "ProductionWindow",
    "DriftMetric",
    "DriftReport",
    "FeedbackKind",
    "FeedbackEvent",
    "HealthStatus",
    "HealthSignal",
    "ScheduledJobKind",
    "ScheduledJobConfig",
]
