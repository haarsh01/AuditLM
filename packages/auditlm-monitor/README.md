# `auditlm-monitor` (Phase 8, ADR 0016)

The production feedback loop: sampled online evaluation over ingested `Trace`s (reusing the
existing evaluators + certified judge via `run_suite`, unmodified), rolling-window drift detection
(PSI/KS, pure Python), production-failure capture into the eval corpus (generalizing Phase 7's
confirmed-exploit regression-capture pattern), feedback-driven judge re-certification (Phase 2's
`calibrate_judge`, reused verbatim), and the continuous health/rollback **signal** (Phase 5's
`evaluate_gate`, reused verbatim via one additive `HealthDriftRule`).

This package owns no infrastructure (no DB, no HTTP, no Celery) — `apps/api` composes it exactly
like it already composes `run_suite`/`evaluate_gate` for on-demand runs (ADR 0013). See
`docs/adr/0016-production-feedback-loop-and-otlp-ingestion.md`.
