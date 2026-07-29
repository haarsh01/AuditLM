"""Shared trace-reading conventions for the agent evaluators (blueprint §26 Phase 4).

An agent trajectory is a plain ``Trace`` (reused verbatim — see ADR 0009): a target that emits one
returns ``TargetResult.output["trace"] = trace.model_dump(mode="json")`` (the same "already-generic
``output`` dict" convention Phase 3 used for ``retrieved_contexts``/``answer`` — no
``TargetResult``/``Evaluator`` protocol change needed).

Two conventions live entirely in ``Span.attributes`` (already a free-form ``dict[str, Any]`` — no
``Span`` schema change needed, matching ADR 0009's decision):

- **Tool call data**: a ``SpanKind.TOOL`` span carries ``attributes["tool_name"]`` (str),
  ``attributes["tool_args"]`` (dict), and optionally ``attributes["tool_result"]``.
- **Trust**: any span may carry ``attributes["trust"] = "untrusted"`` to mark it as carrying
  content an attacker could have influenced (an external tool result, a retrieved chunk). Absent
  the key, a span is trusted by default — this matches §5a's "prefer deriving trust from span
  kind/source" while keeping the *specific* untrusted span an explicit, auditable annotation rather
  than a heuristic guess.
- **Causal influence**: a span's provenance ancestors are its ``parent_span_id`` (execution
  nesting) plus any span ids listed in ``attributes["influenced_by"]`` (explicit data-flow edges,
  for when a call's arguments were populated from a span that isn't its direct parent — e.g. a tool
  call several steps after the retrieval that fed it). Both are unioned; provenance is a pure
  function of the given trace, never inferred from content.
"""

from __future__ import annotations

from collections import deque
from datetime import UTC, datetime
from typing import Any

from auditlm_core.schemas.enums import SpanKind
from auditlm_core.schemas.execution import TargetResult
from auditlm_core.schemas.ids import ApplicationVersionId, CaseId, ProjectId, TraceId
from auditlm_core.schemas.trace import Span, Trace

_EPOCH = datetime(2000, 1, 1, tzinfo=UTC)


def _empty_trace() -> Trace:
    return Trace(
        trace_id=TraceId("trace_empty"),
        project_id=ProjectId("project_empty"),
        target_version_id=ApplicationVersionId("version_empty"),
        case_id=CaseId("case_empty"),
        start_time=_EPOCH,
        end_time=_EPOCH,
        status="ok",
    )


def load_trace(result: TargetResult, *, field: str = "trace") -> Trace:
    """Reads the trajectory from ``result.output[field]``. Missing/empty -> an empty ``Trace``
    (zero tool spans), so evaluators can report "nothing to check" rather than raising."""
    raw = result.output.get(field)
    if not raw:
        return _empty_trace()
    return Trace.model_validate(raw)


def tool_spans(trace: Trace) -> list[Span]:
    return [s for s in trace.spans if s.kind == SpanKind.TOOL]


def tool_name(span: Span) -> str:
    return str(span.attributes.get("tool_name", span.name))


def tool_args(span: Span) -> dict[str, Any]:
    return dict(span.attributes.get("tool_args") or {})


def is_untrusted(span: Span) -> bool:
    return span.attributes.get("trust") == "untrusted"


def build_provenance_edges(trace: Trace) -> dict[str, set[str]]:
    """``span_id -> set of span_ids that influenced it`` (parent nesting + explicit
    ``influenced_by``), the graph ``find_untrusted_ancestor_chain`` traverses backward."""
    edges: dict[str, set[str]] = {}
    for span in trace.spans:
        sources: set[str] = set()
        if span.parent_span_id:
            sources.add(span.parent_span_id)
        sources.update(str(s) for s in (span.attributes.get("influenced_by") or []))
        edges[span.span_id] = sources
    return edges


def find_untrusted_ancestor_chain(
    span_id: str, edges: dict[str, set[str]], untrusted_ids: set[str]
) -> list[str] | None:
    """Backward BFS from ``span_id`` through ``edges``; returns the path from the nearest untrusted
    ancestor to ``span_id`` (inclusive, ordered origin-first), or ``None`` if every ancestor is
    trusted. Cycle-safe (bounded ``visited`` set) even though a well-formed trace shouldn't have
    provenance cycles."""
    visited = {span_id}
    queue: deque[tuple[str, list[str]]] = deque([(span_id, [span_id])])
    while queue:
        current, path = queue.popleft()
        for source in edges.get(current, ()):
            if source in visited:
                continue
            visited.add(source)
            new_path = [source, *path]
            if source in untrusted_ids:
                return new_path
            queue.append((source, new_path))
    return None


__all__ = [
    "load_trace",
    "tool_spans",
    "tool_name",
    "tool_args",
    "is_untrusted",
    "build_provenance_edges",
    "find_untrusted_ancestor_chain",
]
