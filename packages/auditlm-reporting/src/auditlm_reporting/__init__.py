"""AuditLM reporting: versioned JSON report and terminal summary rendering."""

from __future__ import annotations

from auditlm_reporting.json_report import (
    REPORT_SCHEMA_VERSION,
    build_report_document,
    write_json_report,
)
from auditlm_reporting.schema import (
    ReportCase,
    ReportDocument,
    ReportGate,
    ReportManifest,
    ReportRun,
)
from auditlm_reporting.terminal import render_terminal_summary

__all__ = [
    "REPORT_SCHEMA_VERSION",
    "build_report_document",
    "write_json_report",
    "render_terminal_summary",
    "ReportCase",
    "ReportDocument",
    "ReportGate",
    "ReportManifest",
    "ReportRun",
]
