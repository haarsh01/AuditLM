"""JSON report writer — the stable, versioned contract a future dashboard renders directly.

Per ADR 0006, content capture stays off by default: this report never echoes full case
input/output payloads, only ids, tags, risk levels, and evaluator verdicts with evidence
references back to the case id. Field names are stable and JSON-native (no Python-only types) so
a later UI needs zero transformation.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import orjson

from auditlm_core.schemas.entities import EvalRun, GateDecision

REPORT_SCHEMA_VERSION = "1.0.0"


def build_report_document(run: EvalRun, gate: GateDecision) -> dict[str, Any]:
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
        "gate": {
            "id": gate.id,
            "run_id": gate.run_id,
            "policy_id": gate.policy_id,
            "decision": gate.decision.value,
            "reasons": gate.reasons,
            "rule_outcomes": gate.rule_outcomes,
            "decided_at": gate.decided_at.isoformat(),
        },
    }


def write_json_report(run: EvalRun, gate: GateDecision, path: str | Path) -> Path:
    document = build_report_document(run, gate)
    resolved = Path(path)
    resolved.parent.mkdir(parents=True, exist_ok=True)
    resolved.write_bytes(orjson.dumps(document, option=orjson.OPT_INDENT_2))
    return resolved


__all__ = ["REPORT_SCHEMA_VERSION", "build_report_document", "write_json_report"]
