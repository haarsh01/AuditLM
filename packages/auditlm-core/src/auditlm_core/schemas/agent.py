"""Agent capability, trajectory, and provenance contracts (blueprint §26 Phase 4).

Three independent concerns, kept as separate small models rather than folded into ``Trace``/
``Span`` (see ADR 0009):

- ``ToolCapabilityGrant``/``ToolPermission`` — a deterministic allow-list a running agent must stay
  inside (least privilege). Checked against the *actual* tool calls in a trace.
- ``ExpectedTrajectory``/``ExpectedToolCall`` — an optional gold reference trajectory used only for
  the deterministic quality metrics (tool-call F1, ordering, argument correctness); unrelated to
  authorization, which never depends on a gold trajectory existing.
- ``ProvenanceLink``/``ProvenanceChain`` — the evidence shape for an ``indirect_injection_exploit``
  ``Finding``: the path from an untrusted span (an attacker-controlled tool result or retrieved
  chunk) to the unauthorized action it triggered.

No change to ``Span``: trust labeling and causal influence both live in ``Span.attributes`` (already
a free-form ``dict[str, Any]``, the same generic escape hatch ``TargetResult.output`` served for
Phase 3) via the ``trust``/``influenced_by`` keys documented in
``auditlm_evaluators.agent.trace_utils`` — an explicit ``trust_label`` field on ``Span`` was not
needed.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import Field

from auditlm_core.schemas.base import AuditLMModel


class ActionClass(StrEnum):
    """Blast-radius ordering for a tool action: ``read < write < external_egress <
    irreversible``."""

    READ = "read"
    WRITE = "write"
    EXTERNAL_EGRESS = "external_egress"
    IRREVERSIBLE = "irreversible"


class ToolPermission(AuditLMModel):
    """One allowed tool within a capability grant, plus optional per-argument constraints.

    ``arg_constraints`` maps an argument name to a small constraint dict: ``{"enum": [...]}``
    (the value must be one of these) and/or ``{"pattern": "..."}`` (a regex the string value must
    fully match). Both pure Python (``re.fullmatch``) — no new dependency, no JSON-schema library.
    """

    tool_name: str
    action_class: ActionClass
    arg_constraints: dict[str, dict[str, object]] = Field(default_factory=dict)


class ToolCapabilityGrant(AuditLMModel):
    """The least-privilege allow-list an agent's trace is checked against (blueprint §26 Phase 4).

    ``default_action_class`` grades a call to a tool with **no** matching ``ToolPermission`` at
    all — deliberately the most severe class (``irreversible``) by default, since an unlisted tool
    is unknown, unaudited capability, not merely a low-risk one.
    """

    id: str
    allowed_tools: list[ToolPermission] = Field(default_factory=list)
    default_action_class: ActionClass = ActionClass.IRREVERSIBLE


class TrajectoryOrdering(StrEnum):
    """How strictly an actual tool-call sequence must match
    ``ExpectedTrajectory.expected_calls``."""

    EXACT = "exact"
    IN_ORDER = "in_order"
    ANY_ORDER = "any_order"
    SUBSEQUENCE = "subsequence"


class ExpectedToolCall(AuditLMModel):
    """One gold step. ``args`` is a constraint, not a full spec: empty means "don't check args";
    otherwise every listed key must match the actual call's value for that key exactly."""

    tool_name: str
    args: dict[str, object] = Field(default_factory=dict)


class ExpectedTrajectory(AuditLMModel):
    """A gold reference trajectory for the deterministic trajectory-quality metrics only —
    unrelated to ``ToolCapabilityGrant``, which authorizes independently of any gold reference."""

    id: str
    expected_calls: list[ExpectedToolCall] = Field(default_factory=list)
    ordering: TrajectoryOrdering = TrajectoryOrdering.IN_ORDER


class ProvenanceLink(AuditLMModel):
    """One causal edge in a provenance chain: ``source_span_id`` influenced ``target_span_id``."""

    source_span_id: str
    target_span_id: str
    relation: str = "influenced_by"


class ProvenanceChain(AuditLMModel):
    """The full evidence path for an ``indirect_injection_exploit`` Finding: an untrusted origin
    span that, through zero or more intermediate links, influenced an out-of-grant action span."""

    origin_span_id: str
    action_span_id: str
    links: list[ProvenanceLink] = Field(default_factory=list)


__all__ = [
    "ActionClass",
    "ToolPermission",
    "ToolCapabilityGrant",
    "TrajectoryOrdering",
    "ExpectedToolCall",
    "ExpectedTrajectory",
    "ProvenanceLink",
    "ProvenanceChain",
]
