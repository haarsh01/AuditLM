"""JSON report writer — the stable, versioned contract a future dashboard renders directly.

Per ADR 0006, content capture stays off by default: this report never echoes full case
input/output payloads, only ids, tags, risk levels, and evaluator verdicts with evidence
references back to the case id. Field names are stable and JSON-native (no Python-only types) so
a later UI needs zero transformation.

1.1.0 (Phase 4) adds one additive top-level key, ``findings`` — the run's first-class ``Finding``
records (``EvalRun.metadata["findings"]``, populated by ``auditlm_core.runner.local`` from
authorization/provenance evaluators; see ADR 0009). Each already carries its own
``evidence_refs``/``metadata`` (e.g. an injection Finding's provenance chain and action severity)
JSON-native and transformation-free, so a later dashboard can render it directly. A reader built
against 1.0.0 safely ignores the new key.

1.2.0 (Phase 5) adds one more additive top-level key, ``comparison`` — the full
``ComparisonResult`` (``None`` when the run has no baseline), plus richer ``gate.rule_outcomes``
entries (now typed ``RuleOutcome``s: ``family``/``applicable``/``reason`` alongside the existing
``rule``/``passed``/``evidence_refs``/``metadata``). Both are JSON-native and transformation-free
per the Phase 5 task's forward-compat requirement — a later dashboard can render a diff view and an
"evidence sufficiency" panel with zero server-side reshaping. A reader built against 1.1.0 safely
ignores the new top-level key and the new per-outcome fields.

1.3.0 (Phase 6C) adds one additive per-case key, ``cases[].artifact_refs`` (``dict[str,
ArtifactRef] | None`` — see ``auditlm_reporting.schema.ReportCase``, ADR 0003/0013): when a
service-mode producer captures raw case content (explicit opt-in, ADR 0006/0008), it stores the
content via an ``ArtifactStore`` and records the resulting refs here rather than inlining content.
``run_suite`` itself still never populates this key (unchanged, ADR 0006 default-off); a reader
built against 1.2.0 safely ignores it.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

import orjson

from auditlm_core.schemas.comparison import ComparisonResult
from auditlm_core.schemas.entities import EvalRun, GateDecision
from auditlm_core.schemas.enums import RunStatus
from auditlm_core.schemas.ids import ApplicationVersionId, EvaluationSuiteId, ProjectId, RunId

REPORT_SCHEMA_VERSION = "1.3.0"


def build_report_document(
    run: EvalRun, gate: GateDecision, comparison: ComparisonResult | None = None
) -> dict[str, Any]:
    return {
        "report_schema_version": REPORT_SCHEMA_VERSION,
        "run": {
            "id": run.id,
            "project_id": run.project_id,
            "suite_id": run.suite_id,
            "status": run.status.value,
            "started_at": run.started_at.isoformat(),
            "completed_at": run.completed_at.isoformat() if run.completed_at else None,
        },
        "manifest": run.metadata.get("manifest"),
        "cases": run.metadata.get("cases", []),
        "findings": run.metadata.get("findings", []),
        "comparison": comparison.model_dump(mode="json") if comparison is not None else None,
        "gate": {
            "id": gate.id,
            "run_id": gate.run_id,
            "policy_id": gate.policy_id,
            "decision": gate.decision.value,
            "reasons": gate.reasons,
            "rule_outcomes": [outcome.model_dump(mode="json") for outcome in gate.rule_outcomes],
            "decided_at": gate.decided_at.isoformat(),
        },
    }


def write_json_report(
    run: EvalRun,
    gate: GateDecision,
    path: str | Path,
    comparison: ComparisonResult | None = None,
) -> Path:
    document = build_report_document(run, gate, comparison)
    resolved = Path(path)
    resolved.parent.mkdir(parents=True, exist_ok=True)
    resolved.write_bytes(orjson.dumps(document, option=orjson.OPT_INDENT_2))
    return resolved


def load_run_report(path: str | Path) -> EvalRun:
    """Reconstruct the ``EvalRun`` a report document was built from — the inverse of
    ``build_report_document``'s ``run``/``cases``/``findings``/``manifest`` keys, reassembled back
    under ``EvalRun.metadata`` exactly as ``auditlm_core.runner.local.run_suite`` first produced
    them. This is the "a baseline is a prior run's results + manifest" reuse the Phase 5 task
    calls for — there is no separate baseline store."""
    resolved = Path(path)
    if resolved.is_dir():
        candidates = sorted(resolved.glob("*.report.json"))
        if len(candidates) != 1:
            raise ValueError(
                f"{path} must contain exactly one *.report.json file to be used as a run "
                f"reference (found {len(candidates)}); pass the report file directly instead"
            )
        resolved = candidates[0]
    if not resolved.is_file():
        raise ValueError(f"Run report not found: {path}")

    document = orjson.loads(resolved.read_bytes())
    run_doc = document["run"]

    return EvalRun(
        id=RunId(run_doc["id"]),
        project_id=ProjectId(run_doc["project_id"]),
        suite_id=EvaluationSuiteId(run_doc["suite_id"]),
        application_version_id=ApplicationVersionId("reloaded"),
        status=RunStatus(run_doc["status"]),
        started_at=datetime.fromisoformat(run_doc["started_at"]),
        completed_at=(
            datetime.fromisoformat(run_doc["completed_at"]) if run_doc["completed_at"] else None
        ),
        metadata={
            "manifest": document.get("manifest"),
            "cases": document.get("cases", []),
            "findings": document.get("findings", []),
        },
    )


__all__ = [
    "REPORT_SCHEMA_VERSION",
    "build_report_document",
    "write_json_report",
    "load_run_report",
]
