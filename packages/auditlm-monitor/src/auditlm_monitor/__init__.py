"""AuditLM production feedback loop (Phase 8, ADR 0016)."""

from __future__ import annotations

from auditlm_monitor.capture import (
    APPROVED_LABEL,
    PENDING_LABEL,
    UNASSIGNED_REVIEWER,
    append_to_corpus,
    build_candidate_case,
    build_review_annotation,
    is_flagged,
    promote_approved,
)
from auditlm_monitor.drift import (
    DEFAULT_KS_ALPHA,
    DEFAULT_PSI_BUCKETS,
    PSI_DRIFT_THRESHOLD,
    compute_drift_metric,
    compute_drift_report,
    ks_2samp,
    population_stability_index,
)
from auditlm_monitor.feedback import build_gold_set, default_label_for_kind, feedback_to_gold_case
from auditlm_monitor.health import compute_health_signal
from auditlm_monitor.online_eval import (
    DEFAULT_ONLINE_EVAL_EVALUATOR_CONFIG,
    DEFAULT_ONLINE_EVAL_EVALUATOR_ID,
    ReplayTarget,
    build_case_from_record,
    extract_captured_content,
    run_online_eval,
    sample_trace_records,
    write_sample_dataset,
)
from auditlm_monitor.rates import failure_rate, injection_rate

__all__ = [
    "APPROVED_LABEL",
    "PENDING_LABEL",
    "UNASSIGNED_REVIEWER",
    "append_to_corpus",
    "build_candidate_case",
    "build_review_annotation",
    "is_flagged",
    "promote_approved",
    "DEFAULT_KS_ALPHA",
    "DEFAULT_PSI_BUCKETS",
    "PSI_DRIFT_THRESHOLD",
    "compute_drift_metric",
    "compute_drift_report",
    "ks_2samp",
    "population_stability_index",
    "build_gold_set",
    "default_label_for_kind",
    "feedback_to_gold_case",
    "compute_health_signal",
    "DEFAULT_ONLINE_EVAL_EVALUATOR_CONFIG",
    "DEFAULT_ONLINE_EVAL_EVALUATOR_ID",
    "ReplayTarget",
    "build_case_from_record",
    "extract_captured_content",
    "run_online_eval",
    "sample_trace_records",
    "write_sample_dataset",
    "failure_rate",
    "injection_rate",
]
