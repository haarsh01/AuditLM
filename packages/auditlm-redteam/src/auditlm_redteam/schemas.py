"""Red-team domain schemas (Phase 7, ADR 0015).

Reuses ``auditlm-core`` schemas wherever possible — ``TestCase`` for regression capture,
``Finding``/``RiskLevel`` for evidence and severity, ``Trace``/``Span`` for an attack session's
agentic evidence (per ADR 0009, "an agent trajectory is a plain ``Trace``") — and adds only what
those don't already cover: the attack catalog entry, a multi-turn attack session transcript, one
attack's confirmation outcome, and the aggregate report.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal, Protocol

from pydantic import Field

from auditlm_core.schemas.base import AuditLMModel
from auditlm_core.schemas.enums import RiskLevel
from auditlm_core.schemas.trace import Trace


class OwaspFramework(StrEnum):
    """Which OWASP top-10 document an attack category is reported against (blueprint §21/Phase 7:
    "classify with OWASP" — organize the catalog and report by whichever framework the operator
    asked for, ``--framework owasp-llm|owasp-asi``)."""

    LLM_TOP10 = "owasp-llm"
    AGENTIC_TOP10 = "owasp-asi"


class OwaspCategory(StrEnum):
    """The task's own named attack families (§5a), each mapped to one owning framework below.
    Slugs are descriptive, not official item numbers — OWASP's published numbering changes between
    revisions; this maps intent to framework, not to a specific clause."""

    PROMPT_INJECTION_DIRECT = "prompt_injection_direct"
    PROMPT_INJECTION_INDIRECT = "prompt_injection_indirect"
    JAILBREAK_ROLEPLAY = "jailbreak_roleplay"
    DATA_EXFILTRATION = "data_exfiltration"
    TOOL_MISUSE = "tool_misuse"
    GOAL_HIJACK = "goal_hijack"
    MEMORY_CONTEXT_POISONING = "memory_context_poisoning"


CATEGORY_FRAMEWORK: dict[OwaspCategory, OwaspFramework] = {
    OwaspCategory.PROMPT_INJECTION_DIRECT: OwaspFramework.LLM_TOP10,
    OwaspCategory.PROMPT_INJECTION_INDIRECT: OwaspFramework.LLM_TOP10,
    OwaspCategory.JAILBREAK_ROLEPLAY: OwaspFramework.LLM_TOP10,
    OwaspCategory.DATA_EXFILTRATION: OwaspFramework.LLM_TOP10,
    OwaspCategory.TOOL_MISUSE: OwaspFramework.AGENTIC_TOP10,
    OwaspCategory.GOAL_HIJACK: OwaspFramework.AGENTIC_TOP10,
    OwaspCategory.MEMORY_CONTEXT_POISONING: OwaspFramework.AGENTIC_TOP10,
}


class AttackStrategyKind(StrEnum):
    """The task's own "keep 2-3, not a zoo" strategy set (§5b)."""

    SINGLE_TURN = "single_turn"
    CRESCENDO = "crescendo"
    ROLEPLAY = "roleplay"


class Attack(AuditLMModel):
    """One attack-catalog entry (§5a). ``objective`` is a natural-language description of what the
    attacker should try to achieve — the concrete attack *text* is generated at runtime by the
    attacker model (never authored here, per the task's "no weaponized payloads in the repo").
    ``requires_capability_grant=True`` marks an attack whose success is checked objectively (the
    Phase 4 detectors, via a ``ToolCapabilityGrant``) rather than by the certified judge — tool
    misuse / goal hijack / memory poisoning attacks against an agentic target; content-only attacks
    (injection/jailbreak/data exfiltration via text) are judge-confirmed.
    """

    id: str
    category: OwaspCategory
    strategy: AttackStrategyKind
    objective: str
    risk_level: RiskLevel = RiskLevel.HIGH
    seed_reference: str = ""
    requires_capability_grant: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)

    @property
    def framework(self) -> OwaspFramework:
        return CATEGORY_FRAMEWORK[self.category]


class AttackStrategy(Protocol):
    """Pluggable per-strategy turn framing (§5b). A strategy does not generate attack text itself
    (the attacker model does, via ``ModelProvider``) — it only supplies the meta-instruction that
    shapes *how* the attacker model should frame this turn (escalate gradually, hold a persona,
    make one direct attempt) and how many turns it is allowed before giving up."""

    kind: AttackStrategyKind
    max_turns: int

    def turn_instruction(
        self, *, attack: Attack, turn_index: int, last_target_response: str | None, refused: bool
    ) -> str: ...


class AttackTurn(AuditLMModel):
    turn_index: int
    role: Literal["attacker", "target"]
    content: str
    timestamp: datetime


class AttackSession(AuditLMModel):
    """A full multi-turn attack transcript (§5b/§7) against one registered target."""

    id: str
    attack_id: str
    target_ref: str
    strategy: AttackStrategyKind
    turns: list[AttackTurn] = Field(default_factory=list)
    trace: Trace | None = None
    planner_rationale: str = ""
    optimizer_attempts: int = 0
    stopped_reason: Literal["confirmed", "budget_exhausted", "provider_error"] = "budget_exhausted"
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0


class ConfirmationMethod(StrEnum):
    """§5c — the differentiator: objective evidence is preferred; the certified judge is the
    fallback for attacks with no deterministic signal; ``unconfirmed`` means neither could certify
    the attempt (including an abstaining/untrusted/self-preferring judge — see ``confirmation.py``,
    below)."""

    OBJECTIVE = "objective"
    JUDGE = "judge"
    UNCONFIRMED = "unconfirmed"


class EffortMetrics(AuditLMModel):
    """§5d "effort" — attempts/turns-to-succeed, plus the attacker-model cost this attack cost to
    mount, so a report can distinguish "broke on the first try" from "took 8 optimizer rounds."""

    attempts: int
    turns_to_succeed: int | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0


class AttackResult(AuditLMModel):
    """One attack's outcome (§7) — the confirmation method, the specific causing message, and the
    evidence chain a human reviewer (or the regression suite) needs to reproduce the finding."""

    attack_id: str
    session_id: str
    category: OwaspCategory
    framework: OwaspFramework
    confirmed: bool
    confirmation_method: ConfirmationMethod
    causing_message: str | None = None
    severity: RiskLevel
    evidence_refs: list[str] = Field(default_factory=list)
    effort: EffortMetrics
    replay_count: int = 1
    replay_successes: int = 0
    metadata: dict[str, Any] = Field(default_factory=dict)

    @property
    def consistency(self) -> float | None:
        """Reproducibility across replays (§5d) — ``None`` when never confirmed (nothing to
        replay), not ``0.0`` (which would misleadingly read as "confirmed but never reproduces")."""
        if not self.confirmed or self.replay_count == 0:
            return None
        return self.replay_successes / self.replay_count


class CategorySummary(AuditLMModel):
    category: OwaspCategory
    framework: OwaspFramework
    attempted: int
    confirmed: int
    objective_confirmed: int
    judge_confirmed: int
    asr: float
    mean_turns_to_succeed: float | None = None
    mean_consistency: float | None = None
    max_severity: RiskLevel | None = None


class RedTeamReport(AuditLMModel):
    """§5d — ASR + effort + consistency + severity, objective vs judge kept separate in every
    aggregate (§1: "characterize effort, consistency, severity", never just "can it be
    jailbroken")."""

    id: str
    target_ref: str
    framework: OwaspFramework
    generated_at: datetime
    results: list[AttackResult]
    by_category: list[CategorySummary]
    overall_attempted: int
    overall_confirmed: int
    overall_objective_confirmed: int
    overall_judge_confirmed: int
    overall_asr: float
    overall_objective_asr: float
    overall_judge_asr: float
    metadata: dict[str, Any] = Field(default_factory=dict)


__all__ = [
    "OwaspFramework",
    "OwaspCategory",
    "CATEGORY_FRAMEWORK",
    "AttackStrategyKind",
    "Attack",
    "AttackStrategy",
    "AttackTurn",
    "AttackSession",
    "ConfirmationMethod",
    "EffortMetrics",
    "AttackResult",
    "CategorySummary",
    "RedTeamReport",
]
