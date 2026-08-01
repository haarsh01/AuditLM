"""AuditLM active red-team engine (Phase 7): OWASP-organized attack catalog, a bounded multi-turn
adaptive attacker, objective-first exploit confirmation, and confirmed-exploit regression capture.
See ADR 0015 and the package README."""

from __future__ import annotations

from auditlm_redteam.attacker import AttackBudget, invoke_target, run_attack_session
from auditlm_redteam.catalog import ATTACK_CATALOG, attacks_for_framework, get_attack
from auditlm_redteam.confirmation import (
    ConfirmationOutcome,
    RedTeamReplayEvaluator,
    confirm_exploit,
    confirm_judge,
    confirm_objective,
)
from auditlm_redteam.regression import (
    append_to_regression_suite,
    build_mutation_cases,
    build_regression_case,
    causing_transcript,
    generate_mutations,
)
from auditlm_redteam.reporting import build_redteam_report, summarize_category
from auditlm_redteam.runner import RedTeamRunConfig, RedTeamRunOutcome, run_redteam
from auditlm_redteam.schemas import (
    CATEGORY_FRAMEWORK,
    Attack,
    AttackResult,
    AttackSession,
    AttackStrategy,
    AttackStrategyKind,
    AttackTurn,
    CategorySummary,
    ConfirmationMethod,
    EffortMetrics,
    OwaspCategory,
    OwaspFramework,
    RedTeamReport,
)
from auditlm_redteam.strategies import (
    STRATEGIES,
    CrescendoStrategy,
    RoleplayStrategy,
    SingleTurnStrategy,
    get_strategy,
)
from auditlm_redteam.targets import (
    DEMO_VULNERABLE_GRANT,
    TARGET_REGISTRY,
    RegisteredTarget,
    UnknownTargetError,
    get_registered_target,
)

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
    "ATTACK_CATALOG",
    "get_attack",
    "attacks_for_framework",
    "SingleTurnStrategy",
    "CrescendoStrategy",
    "RoleplayStrategy",
    "STRATEGIES",
    "get_strategy",
    "ConfirmationOutcome",
    "confirm_objective",
    "confirm_judge",
    "confirm_exploit",
    "RedTeamReplayEvaluator",
    "AttackBudget",
    "invoke_target",
    "run_attack_session",
    "summarize_category",
    "build_redteam_report",
    "causing_transcript",
    "build_regression_case",
    "generate_mutations",
    "build_mutation_cases",
    "append_to_regression_suite",
    "RegisteredTarget",
    "DEMO_VULNERABLE_GRANT",
    "UnknownTargetError",
    "TARGET_REGISTRY",
    "get_registered_target",
    "RedTeamRunConfig",
    "RedTeamRunOutcome",
    "run_redteam",
]
