# 0010. Scientific gating and the policy DSL

## Status

Accepted

## Context

Phase 5 (blueprint §9.7, §17, §26 Phase 5) adds baseline-vs-candidate comparison and the full
policy-as-code gate ADR 0005 deferred. Four design questions had to be settled before writing any
statistics or gate code:

1. How should baseline and candidate be compared — paired or independent samples?
2. How should testing many metrics across many slices avoid false "regressions" from noise?
3. How does the gate know an eval set is too small/noisy to trust, and what does it do about it?
4. What shape does the policy document actually take, now that Phase 5 has to build it?

## Decision

### Paired comparison, not independent samples

Baseline and candidate are run over the *same* dataset (same case ids). Every statistic
(`auditlm_core.stats`) operates on the per-case **difference**, never on two independently
computed means compared via overlapping confidence intervals: `paired_bootstrap_diff` resamples
case indices (the independent unit) with replacement; `mcnemar` conditions on discordant pairs
only. This is standard (pairing controls for item difficulty and is strictly more powerful than
an independent-samples test) and is what blueprint §9.7 asks for directly.

`stats.power`/`stats.bootstrap` model a one-sample (paired-difference) test throughout — `variance`
is always the sample variance of the paired differences, never a per-arm variance.

### Multiplicity correction across the whole metric×slice family, once

`auditlm_core.compare.compare_runs` computes every (metric, slice) p-value first, then corrects
the entire vector together (Holm–Bonferroni by default, Benjamini–Hochberg as an option) — not
per-slice separately. Slicing more finely is exactly the multiple-comparison problem the
correction exists to guard against; correcting per-slice would silently defeat it.

`MetricComparison.corrected_p_value`/`statistically_significant` drive the gate's significance
checks; the raw (uncorrected) `p_value`/`ci_low`/`ci_high` are kept alongside for display — CIs
are not themselves multiplicity-adjusted (a documented simplification: adjusting percentile
bootstrap CIs for multiplicity has no single standard closed form the way p-value correction
does; the corrected p-value is the actual significance gate).

### Power/MDE against a conventional reference effect, not the observed delta — and a
dedicated `INSUFFICIENT_EVIDENCE` decision

The obvious first design — "power to detect the effect we observed" — has a well-known pathology
(the "power approach paradox"): the power to detect a true effect of exactly zero is always ≈α
regardless of sample size, so a perfectly unchanged, zero-variance slice would misreport itself as
underpowered. `auditlm_core.compare` instead computes `power`/`mde`/`additional_cases_needed`
against Cohen's (1988) conventional "small" effect size (`d=0.2`, converted to raw units via the
paired-diff standard deviation), a stats-methodology constant independent of any specific release
policy — with one explicit special case: when every paired case matched exactly (zero variance
*and* zero delta), that is treated as maximal evidence of no regression (`power=1.0`), not the
paradox case, since there is no variance to be underpowered against.

This keeps `compare_runs` itself free of any accept/reject threshold (`CLAUDE.md` §9, "no
thresholds hard-coded in metrics") — `alpha`/`power_target`/bootstrap `b`/`seed` are the only
tunables, all experimental-design parameters, not business thresholds. A `PowerRule` in the policy
DSL applies its own `min_power`/`max_mde` bar against these precomputed fields.

`Decision` gains a fourth member, `INSUFFICIENT_EVIDENCE` (`auditlm_core.schemas.enums`), distinct
from `WARN`/`BLOCK`: it means the eval set could not support a release decision on some metric a
policy's `power_requirements` rule cares about, and is recorded as such in `GateDecision.decision`
and the JSON report — never silently resolved to `PASS`. It composes with the existing decision
ladder exactly like the other additive rules (a would-be PASS becomes INSUFFICIENT_EVIDENCE; an
existing WARN/BLOCK is preserved with the reason appended, never downgraded). The CLI's exit codes
stay exactly PASS/WARN/BLOCK/ERROR (blueprint §19.1) — `INSUFFICIENT_EVIDENCE` maps to a WARN or
BLOCK exit code via `PolicySpec.insufficient_evidence_severity` (default `warn`), a policy-level
choice recorded on `GateDecision.metadata` so the CLI doesn't need to re-parse the policy spec.

### Typed, structured policy rules — not the blueprint's free-text expression strings

Blueprint §17.2's illustrative `ReleasePolicy` YAML uses free-text expression strings for hard
blocks (`finding.severity in ["critical"]`, `metric.secret_leakage_rate > 0`). Phase 5 instead
types every rule family as a Pydantic model with explicit fields
(`auditlm_core.schemas.policy_spec`: `HardBlockRule`/`RequirementRule`/`RegressionRule`/
`PowerRule`, each with a `comparator`/`threshold` or `max_allowed_drop`/`direction` shape, plus an
`id` and free-text `description` for humans) rather than parsing and safely evaluating a small
embedded expression language. `PolicySpec`'s *top-level* keys (`hardBlocks`, `minimumCases`,
`confidenceLevel`, `powerRequirements`, …) keep the blueprint's exact camelCase spelling via
Pydantic aliases (`populate_by_name=True`), so a policy document still reads like the blueprint's
canonical example at the envelope level; only the per-rule field shape is original since the
free-text expression shape has no direct typed equivalent.

`RegressionRule`/`PowerRule` carry an optional `slice: str | None` — scoping a rule to one tag's
comparison, not just the aggregate, is how "severe slice failure cannot be hidden by aggregate
mean" (blueprint §26 Phase 5 acceptance criterion) is satisfied structurally rather than by
convention.

### The Phase 1–4 always-on guards stay guards, not user-authored DSL rules

Critical-case failure → BLOCK, untrusted-judge results → cannot PASS, excessive abstention →
WARN/BLOCK, and any critical `Finding` → BLOCK (§0/§8's "regression-tested" requirement) remain
exactly the hard-coded, unconditional checks they were in Phases 1–4 — evaluated first, before any
DSL rule, in `auditlm_core.policy.gate.evaluate_gate`, and never expressible or disable-able via a
policy document. A confirmed capability violation or injection exploit must always BLOCK; making
that contingent on how a specific policy happens to be authored would reopen exactly the gap the
deterministic-reference-monitor design (ADR 0009) exists to close. The DSL's four rule families
(`hard_blocks`/`requirements`/`regressions`/`power_requirements`) are additive on top, evaluated
after the guards in the same function — one composition path, never forked.

### `Policy.spec` stays an untyped dict; `GateDecision.rule_outcomes` becomes typed

`Policy.spec: dict[str, Any]` is unchanged at the schema/persistence level — any JSON/YAML policy
document still stores verbatim, and `auditlm_core.policy.dsl.parse_policy_spec` parses it into a
`PolicySpec` only at evaluation time (the same "raw JSON in, typed model out at the boundary"
pattern `LocalSuiteConfig` already uses for suite configs). An empty spec (`Policy(spec={})`, the
CLI's historical default) parses to an all-defaults `PolicySpec` — every existing caller keeps
working unchanged, satisfying §0/§6's backward-compatibility requirement.

`GateDecision.rule_outcomes` changes from `list[dict[str, Any]]` to `list[RuleOutcome]` (typed,
additive `family`/`applicable`/`reason` fields alongside the existing `rule`/`passed`/
`evidence_refs`/`metadata`) — this *is* the "types the policy" change §0/§6 call for, and it is a
breaking change to any code that did dict-subscript access on a `GateDecision`'s rule outcomes
(migrated: `tests/unit/test_policy_gate.py`, `tests/unit/factories.py`). The JSON report shape
itself stays additive-only (`json_report.py` now calls `.model_dump(mode="json")` per outcome,
same keys plus the new ones; report schema version bumped 1.1.0 → 1.2.0).

### Fail closed

`parse_policy_spec`/`load_policy` raise `PolicySpecError` on an invalid or unparseable spec —
propagated out of `evaluate_gate`, never caught internally and silently defaulted to PASS. The CLI
wraps it into the established `error:` + `ExitCode.ERROR` contract, the same pattern as
`SuiteConfigError`/`UnknownEvaluatorError`. A missing baseline for a `regressions`/
`power_requirements` rule reports that rule `applicable=False` (N/A), not a crash and not a
silent pass/fail.

## Consequences

- No change to `EvaluationResult`, `Evaluator`/`TargetAdapter` protocols, or `Policy.spec`'s type —
  Phase 5 is additive at the schema level except `GateDecision.rule_outcomes`'s type (see above).
- `auditlm_core.compare`/`auditlm_core.stats`/`auditlm_core.policy.dsl` add zero new external
  runtime dependencies — pure `random`/`statistics`/`math`, per the Phase 5 task's explicit
  constraint. `statistics.NormalDist` (stdlib since 3.8) supplies the exact standard-normal
  CDF/quantile the power calculations need, avoiding a hand-rolled approximation.
- A policy author cannot express the blueprint's free-text hard-block examples verbatim
  (`finding.severity in [...]`) — they either fall under an always-on guard already (any critical
  Finding already forces BLOCK unconditionally) or need a typed `HardBlockRule` naming a specific
  metric/threshold instead.
- `RegressionRule`/`PowerRule` scoped to a slice require that slice to exist in the comparison
  (a tag present in the dataset); a policy referencing a slice or metric absent from a given run
  degrades to `applicable=False`, not an error — lets one shared org-wide policy reference metrics
  not every suite produces.

## Alternatives considered

- **Compute post-hoc power against the observed delta directly.** Rejected: the power-approach
  paradox above would flag every exactly-unchanged slice as underpowered, which is actively wrong
  and would erode trust in the INSUFFICIENT_EVIDENCE signal.
- **Adjust bootstrap CIs for multiplicity too (e.g., a Bonferroni-widened percentile CI).**
  Deferred: no single standard closed form; corrected p-values already drive the actual
  significance decision, and the raw CI remains useful, clearly-labeled display information.
- **A general expression/scripting language for policy rules (Rego/OPA, Python expressions,
  a hand-rolled mini-parser).** Rejected again in Phase 5, reaffirming ADR 0005's Phase 0
  decision: adds a new dependency or a second embedded language to sandbox safely, for a
  scoped, bounded rule surface that typed Pydantic models already cover.
- **A separate `Decision` value bypassing the WARN/BLOCK exit-code set, or a fifth CLI exit
  code for `INSUFFICIENT_EVIDENCE`.** Rejected: blueprint §19.1's exit codes are a stable external
  contract; mapping through the existing `PolicySpec.insufficient_evidence_severity` choice keeps
  that contract intact while still making the distinct *decision* (as opposed to exit code) fully
  visible in the gate record and report.

