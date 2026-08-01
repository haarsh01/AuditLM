# auditlm-redteam

Active, adaptive red-teaming for LLM/RAG/agent applications (Phase 7). An OWASP-organized attack
catalog, a bounded black-box multi-turn adaptive attacker (Planner → Attacker → Verifier →
Optimizer), and objective-first exploit confirmation: a confirmed exploit is either an objective,
reproducible policy violation (the Phase 4 capability/provenance detectors) or a certified-judge
verdict — never a raw text opinion. Every confirmed exploit becomes a permanent, mutation-hardened
regression `TestCase` that feeds the standard `run_suite`/gate pipeline. See
`docs/adr/0015-red-team-engine-and-confirmed-exploit-gating.md`.

This package attacks only registered targets it is explicitly pointed at (see `targets.py`) — it is
a defensive assurance tool, not a general-purpose attack service. No weaponized attack strings are
committed here: seeds reference established public red-team corpora and mutation/template
strategies; concrete attack text is generated at runtime by the configured attacker model (or, for
the offline/CI path, a deterministic test double — never a real network call in tests).
