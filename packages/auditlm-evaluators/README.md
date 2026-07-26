# auditlm-evaluators

Deterministic evaluators (Phase 1): `exact_match`, `contains`. RAG (Phase 3), agent (Phase 4),
and model-judge evaluators are not yet implemented.

Each evaluator implements the synchronous `Evaluator` protocol from
`auditlm_core.schemas.execution` and is registered by id in `auditlm_evaluators.registry`.
