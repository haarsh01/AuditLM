# 0014. RBAC: per-principal API keys, fixed roles, and an access audit log

## Status

Accepted

## Context

Phases 6B/6C (ADR 0012) gave the service a single shared bearer token (`AUDITLM_API_TOKEN`):
required on every mutating endpoint, optionally required on reads
(`AUDITLM_API_REQUIRE_AUTH_FOR_READS`, default off). There was no per-user identity — a run
trigger's `requested_by` and a review's `reviewer` were self-reported free-text fields, not an
authenticated claim, and PROJECT_STATE.md flagged this explicitly as a Phase 6C known limitation.
Phase 6D replaces that shared secret with per-principal API keys and a fixed role model, extending
the *same* FastAPI dependency the shared token used rather than adding a second auth path. Four
questions had to be settled first:

1. What identifies a principal, and how is a key verified without adding a new runtime dependency
   (no bcrypt/argon2, no SSO library)?
2. What does "deny by default" mean for reads, given ADR 0012 explicitly made reads optional?
3. How does an operator get the *first* admin credential without a hardcoded default ever existing?
4. What, exactly, gets written to an access audit log, and how does it stay free of case content
   (ADR 0006)?

## Decision

### Keys: high-entropy tokens, salted-hash at rest, prefix-only display

`api_keys` (`id`, `name`, `role`, `key_hash`, `key_salt`, `key_prefix`, `created_at`, `revoked_at`).
A key is `secrets.token_urlsafe(32)` prefixed `alm_`; only a per-key random salt
(`secrets.token_hex(16)`) and `sha256(salt + raw_key)` are ever stored, plus the first 12 characters
as `key_prefix` for display/lookup. Verification hashes the presented token with the candidate row's
stored salt and compares via `hmac.compare_digest` — constant-time, and safe without a slow KDF
specifically *because* the key itself is a 256-bit random secret, not a human-chosen password
(brute-forcing the hash requires guessing the token). Revocation is immediate (`revoked_at` set;
checked on every request, never cached). No new runtime dependency: `secrets`/`hashlib`/`hmac` are
stdlib, exactly per this phase's hard boundary.

### One dependency, extended — `auth.py::require_permission(permission)`

`auth.py` (the same module the shared token lived in) now resolves `Authorization: Bearer <key>` to
a `Principal` (`id`, `name`, `role`) by prefix-lookup + hash-compare against `api_keys`, then checks
the principal's role against the endpoint's required `Permission` (`read`/`write`/`admin`). Every
existing router swapped `require_token`/`require_token_for_reads` for
`require_permission(Permission.READ | WRITE | ADMIN)` — there is no second/parallel auth
mechanism; the old functions are gone, not merely unused. **Deny by default, unconditionally**: a
missing, malformed, unknown, or revoked key is a 401 on every guarded route, reads included —
`AUDITLM_API_REQUIRE_AUTH_FOR_READS` (which made reads optionally-open) is removed along with the
shared token; there is no longer an "open reads" mode. A valid key whose role doesn't cover the
required permission is a 403.

### Fixed 3-role hierarchy, not a matrix

`Role` = `viewer < operator < admin`, each a strict superset of the one before it (viewer reads;
operator reads + triggers runs + submits reviews; admin also manages keys). Because the ordering is
total, permission checking is one rank comparison (`_ROLE_RANK[role] >= _ROLE_RANK[permission]`),
not a per-endpoint matrix to keep in sync as routes are added — matching the task's explicit "fixed
3 roles, no custom/fine-grained roles" scope. `Permission.READ`/`WRITE`/`ADMIN` map to the minimum
role rank each requires; a route's `Depends(require_permission(...))` *is* its permission
declaration, colocated with the route instead of living in a separate table.

### Admin bootstrap: an env value the operator chooses, never a default

`AUDITLM_API_ADMIN_BOOTSTRAP_KEY` unset means `ensure_bootstrap_admin()` is a no-op — there is no
admin credential until an operator sets this to a secret of their own choosing and runs
`auditlm bootstrap-admin-key` once (idempotent: a second run, or a changed env value after the
first, is a no-op — rotate by revoking the `bootstrap-admin` row and re-running). This is an
explicit CLI action (mirroring `auditlm ingest`'s deferred-import, `[service]`-extra pattern), not
an automatic action on service startup — an admin credential materializing silently on every
container restart from a possibly-stale env value is exactly the kind of implicit default this
phase is trying to avoid. Migration path for a Phase 6B/6C deployment: set the bootstrap env var,
run the command, sign in with that value, issue real per-user keys from `POST /admin/keys`, then
stop using the bootstrap value day-to-day. The shared `AUDITLM_API_TOKEN`/
`AUDITLM_API_REQUIRE_AUTH_FOR_READS`/`NEXT_PUBLIC_API_TOKEN` env vars no longer exist at all (not
merely deprecated) — `Settings` has no field for them.

### Audit log: append-only, ids only, written where a principal is actually known

`audit_log` (`id`, `principal_id`, `principal_name`, `action`, `resource_id`, `created_at`) —
`auth.record_audit()` is called from `POST /runs` (`run_trigger`), `POST /review-queue/:caseId`
(`review_submit`), and `POST`/`DELETE /admin/keys` (`key_issue`/`key_revoke`), each with the
`Principal` `require_permission` already resolved for that request — never on a read path. It never
receives case/prompt/output content (ADR 0006): `action` and `resource_id` are identifiers, nothing
else. `auditlm ingest` (a direct-DB-connection CLI path that has never gone through this dependency,
before or after this phase — see ADR 0012) also writes an entry, using a fixed `cli-operator`
identity rather than a resolved `Principal`, since there is no bearer token to resolve there; this is
the same trust boundary a local `alembic upgrade` already crosses, just made visible in the log too.
Writes and their audit entry commit or roll back together (one call, no separate commit) so the log
can't silently drift from what actually happened.

### Frontend: a client-stored key, not a build-time secret

`NEXT_PUBLIC_API_TOKEN` (baked into the bundle at build time, ADR 0012's documented
single-organization/local-only compromise) is gone. `KeyEntry` lets an operator paste their own key
once; `key-store.ts` keeps it in `localStorage` and every `http-client.ts` request — reads included,
not just the one write endpoint 6B/6C needed it for — sends it as the bearer token. `GET /me`
resolves the stored key to a `PrincipalView`; `useAuth()`/`hasRole()` gate "New run" (`runs` screen),
the review-submit form (`review-row.tsx`), and the `Admin` nav link/`app/admin/keys` screen
purely client-side — the API's own `require_permission` is the actual enforcement boundary, this is
only about not showing a control the caller can't use. `fixture-client.ts` seeds three fixture keys
(one per role) so Playwright can switch roles by writing to `localStorage` before navigating; when no
key has ever been stored it resolves as admin (distinct from an explicit sign-out, which stores `""`
rather than removing the item) — the offline demo default this repo has always had, so no test that
predates this phase needed to change.

## Consequences

- Every prior contract shape (`RunSummary`, `CaseEvidence`, `Policy`, `ReportDocument`,
  `RunRequestStatus`, …) is byte-for-byte unchanged. `GET /me` and `GET/POST /admin/keys`,
  `DELETE /admin/keys/:id` are the only new HTTP surface; all four are additive.
- `RunTriggerRequest.requested_by`/`ReviewAnnotationRequest.reviewer` remain client-supplied
  free-text display fields (unchanged shape) — they are *not* replaced by the authenticated
  principal. The audit log, not these fields, is now the trustworthy record of who actually
  performed a write; conflating the two would have been a request/response shape change this task's
  stop conditions explicitly warned against making without asking first.
- No multi-tenant row-level data isolation: roles gate *actions* (can this principal write/manage
  keys), not *visibility* (every authenticated principal, viewer included, sees every run/policy/
  finding). A viewer key is a read-only credential for the whole deployment, not a scoped one.
- No custom/fine-grained roles or per-resource ACLs — three fixed roles only, per the task's hard
  boundary; a deployment needing finer-grained access control needs a later, explicitly-scoped
  phase.
- Policy management has no HTTP endpoint at all (ingested via the CLI's direct-DB path, ADR 0012) —
  "admin manages policies" is therefore enforced by the same local-operator trust boundary ingest
  already relied on, not by a new `POST /policies` this phase deliberately did not add.
- `require_permission` performs one DB query (a prefix-indexed `SELECT`) per guarded request — no
  caching layer. Acceptable at this phase's scale; revisit if per-request auth latency ever matters
  enough to trade away "revocation takes effect on the very next request."

## Alternatives considered

- **JWT/session-based auth, or an OAuth/SSO integration.** Rejected as over-scoped — the task asks
  for API keys specifically; this phase's hard boundary explicitly excludes SSO/OIDC/SAML/password
  login, deferred to a future phase.
- **bcrypt/argon2 for key hashing.** Rejected: a slow password KDF defends against brute-forcing a
  *low-entropy, human-chosen* secret. A `secrets.token_urlsafe(32)` key already has 256 bits of
  entropy; a salted `sha256` plus constant-time compare is the correct, dependency-free tool for
  verifying a high-entropy random token, not a password.
- **A full user/principal table with self-service signup.** Rejected: a key identifies a principal
  well enough for this phase's audit/permission needs (`name` + `role`) without a parallel
  users/accounts model the task didn't ask for; explicitly deferred (Forward-compat).
- **Automatic admin bootstrap on service startup when the env var is set.** Rejected in favor of an
  explicit one-time CLI command: a privileged credential silently (re)appearing on every container
  restart from whatever the env currently holds is a worse default than requiring one deliberate
  action, and it also avoids a FastAPI-lifespan/test-database-readiness ordering hazard the
  CLI-command approach doesn't have.
- **Let `require_permission` replace `requested_by`/`reviewer` with the authenticated principal's
  name.** Considered, but changes two existing request/response-adjacent fields' *meaning* (not
  just who's allowed to call the endpoint) without being asked to — deferred to the audit log
  instead, which was explicitly in scope.
- **Per-resource/project-scoped ACLs (viewer of project A can't see project B).** Rejected —
  multi-tenant row-level visibility scoping is a bigger data-model and query-filter change the task
  explicitly named out of scope; roles here gate actions, not per-row visibility.

## Forward-compat

Deferred, documented, not built: SSO/OIDC/password-based login/self-service signup; a full
user/principal model independent of "a key IS a principal"; multi-tenant row-level project scoping;
custom/fine-grained roles or per-resource ACLs; key rotation/expiry policies beyond manual
issue+revoke; per-principal rate limiting (now possible in principle since a principal exists, but
not wired up this phase).
