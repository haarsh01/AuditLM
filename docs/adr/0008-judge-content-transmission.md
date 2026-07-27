# 0008. Judge content transmission

## Status

Accepted

## Context

ADR 0006 sets content capture off by default everywhere: prompt and output content is never
logged, persisted, or printed unless capture is explicit, scoped, and redacted. Phase 1's
deterministic evaluators (`exact_match`, `contains`) never needed an exception to this — they
compare values locally and never send case content anywhere.

Phase 2's `RubricJudge` (`auditlm_evaluators.judge.rubric_judge`) is different in kind, not degree:
grading a candidate answer against a rubric *requires* sending the case input and the target's
output to a model provider (Anthropic today, an OpenAI-compatible provider later) over the
network. There is no way to "turn off" this transmission and still have the judge do its job — the
provider cannot grade what it cannot see. ADR 0006's "explicit, scoped, redacted" rule needs an
extension that says what "explicit" means for a component whose entire function is transmission,
rather than a rule that could be read as forbidding judges outright.

## Decision

Content transmission to a judge's model provider is real and unavoidable, so it is made an
**explicit, enforced precondition** rather than a passive default:

- `RubricJudge.__init__` requires `content_transmission_consent=True`. Constructing a judge with
  this unset (the default) raises `ValueError` immediately — there is no silent default-on path.
  A suite config must set `"content_transmission_consent": true` in the `rubric_judge` evaluator's
  config for `auditlm run` to use it at all (`auditlm_evaluators.registry._build_rubric_judge`).
- `RubricJudge` accepts an optional `redact: Callable[[str], str]` hook applied to the target
  output text before it is ever placed in a prompt, so an operator can scrub known-sensitive
  patterns (emails, account IDs, etc.) before transmission without forking the judge.
- What crosses the ADR 0006 boundary stays bounded even after transmission: the response cache
  (`auditlm_core.providers.cache.ResponseCache`) stores parsed structured verdicts and usage
  bookkeeping by default, never the raw prompt (only its SHA-256 hash, as part of the cache key)
  and never the raw response free-text, unless `content_capture=True` is passed explicitly. Every
  `EvaluationResult.rationale` the judge produces is instructed (in
  `auditlm_evaluators.judge.prompts.build_judge_prompt`) to be evidence-linked and non-quoting,
  matching the deterministic evaluators' existing rationale convention.
- Judge quality is itself gated: `auditlm_evaluators.judge.calibration.calibrate_judge` produces a
  `JudgeReliabilityCertificate`, and `auditlm_core.policy.gate.evaluate_gate` refuses to let a case
  graded only by a judge with a missing or untrusted certificate resolve to PASS. This is a
  reliability control, not a content-transmission control, but it is recorded here because it is
  the other half of "don't let an under-scrutinized judge quietly become authoritative."

## Consequences

- A suite config author must make an active choice (`content_transmission_consent: true`) before
  any case content leaves the machine via a judge — the same "forgot to configure it" failure mode
  ADR 0006 was written to prevent for capture cannot happen silently for judges either.
- The redaction hook is opt-in and operator-supplied; this ADR does not ship a redaction policy or
  PII detector. A future phase that needs a shared redaction library should record that decision
  separately rather than growing ad hoc regexes inside the judge.
- `FakeProvider` (`auditlm_core.providers.fake`) never leaves the process (no network, no real
  content transmission concern), but `RubricJudge` still requires
  `content_transmission_consent=True` to use it — consistency of the consent gate matters more
  than optimizing it away for the one provider that happens not to need it.
- Anthropic's own terms and this repository's non-goals (`CLAUDE.md` §9: "treat every LLM output
  as untrusted input") already govern what content is safe to send; this ADR is about AuditLM's own
  default posture, not a substitute for an operator's data-handling review before pointing a judge
  at real production content.

## Alternatives considered

- **Silently allow transmission whenever a provider is configured.** Rejected: this is exactly the
  "implicit side effect of running an evaluation" ADR 0006 rejected for content capture, and a
  judge is a much larger blast radius (every graded case, not just a debug flag) than what ADR
  0006 originally covered.
- **Block judge content transmission entirely until a full redaction pipeline exists.** Rejected:
  it would make the judge unusable in Phase 2, which the task explicitly scopes to include a
  working `RubricJudge`. An explicit consent flag plus an optional redaction hook is a real,
  usable control today; a mandatory redaction pipeline is a reasonable future phase, not a
  precondition for shipping the judge at all.
