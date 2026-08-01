/**
 * The Phase 6A implementation of the `lib/api/` seam (ADR 0011): reads the real fixtures in
 * `fixtures-data.ts`. Used whenever `NEXT_PUBLIC_API_BASE_URL` is unset — the default, so the app,
 * its component tests, and its Playwright suite all run fully offline with zero backend. See
 * `client.ts` for the dispatch between this and `http-client.ts` (the Phase 6B implementation of
 * the same shape).
 */
import type { ApiClient } from "@/lib/api/contract";
import {
  CASE_EVIDENCE_BY_RUN,
  CERTIFICATE_FIXTURES,
  COMPARISON_FIXTURES,
  DRIFT_REPORT_FIXTURES,
  HEALTH_SIGNAL_FIXTURES,
  POLICY_FIXTURES,
  REVIEW_QUEUE_FIXTURE,
  RUN_DOCUMENTS,
} from "@/lib/api/fixtures-data";
import { ApiAuthError, ApiNotFoundError } from "@/lib/api/errors";
import { getStoredApiKey } from "@/lib/api/key-store";
import { roleAtLeast } from "@/lib/api/rbac";
import type {
  ApiKeyCreateInput,
  ApiKeyCreated,
  ApiKeySummary,
  CaseEvidence,
  CaseTraceSpan,
  PrincipalView,
  RunRequestStatus,
  TriggerRunInput,
} from "@/lib/api/types";
import { summarizeRun } from "@/lib/api/types";
import type { HumanAnnotation, RiskLevel } from "@/lib/types";

// Mirrors auditlm_api.suites_registry.SUITE_REGISTRY (ADR 0013) — the only suite key the fixture
// trigger simulation (and the real backend) accepts.
const KNOWN_SUITE_KEYS = new Set(["support-bot-http"]);
// The fixture-mode "trigger" has no real worker to run — it simulates one against this existing
// fixture run so the completed state has somewhere real to point a viewer at.
const SIMULATED_COMPLETION_RUN_ID = "run_b22594e83b8d";

interface RawTestCase {
  input: Record<string, unknown>;
  expected: Record<string, unknown>;
  reference_contexts: string[];
  tags: string[];
  risk_level: RiskLevel;
}

interface RawEvidence {
  test_case?: RawTestCase;
  target_output?: Record<string, unknown> & { trace?: { spans?: CaseTraceSpan[] } };
}

// A small fixed delay so loading states are real and observable, matching the latency a real
// HTTP call has — never long enough to make the fixture-backed app feel slow.
const FIXTURE_LATENCY_MS = 120;

function withLatency<T>(value: T): Promise<T> {
  return new Promise((resolve) => setTimeout(() => resolve(value), FIXTURE_LATENCY_MS));
}

// In-memory mutable copy so `submitAnnotation` can optimistically-persist within a session
// without touching the imported fixture module (module-level state, reset on page reload —
// documented as the 6A mock; the live client persists this for real).
let reviewQueueStore: HumanAnnotation[] = [...REVIEW_QUEUE_FIXTURE];

// ADR 0014 — fixture-mode RBAC. Three seeded keys, one per role, so `KeyEntry`/Playwright can
// switch roles by pasting a different one; unset (the default, matching every pre-6D fixture
// test) resolves as admin so nothing is hidden unless a test deliberately signs in as less.
const DEFAULT_RAW_KEY = "alm_fixture_admin_key";
const FIXTURE_KEY_CREATED_AT = "2026-01-01T00:00:00Z";

interface FixtureKeyRecord extends ApiKeySummary {
  rawKey: string;
}

let apiKeysStore: FixtureKeyRecord[] = [
  {
    id: "key_fixture_viewer",
    name: "fixture-viewer",
    role: "viewer",
    keyPrefix: "alm_fixtur",
    createdAt: FIXTURE_KEY_CREATED_AT,
    revokedAt: null,
    rawKey: "alm_fixture_viewer_key",
  },
  {
    id: "key_fixture_operator",
    name: "fixture-operator",
    role: "operator",
    keyPrefix: "alm_fixtur",
    createdAt: FIXTURE_KEY_CREATED_AT,
    revokedAt: null,
    rawKey: "alm_fixture_operator_key",
  },
  {
    id: "key_fixture_admin",
    name: "fixture-admin",
    role: "admin",
    keyPrefix: "alm_fixtur",
    createdAt: FIXTURE_KEY_CREATED_AT,
    revokedAt: null,
    rawKey: DEFAULT_RAW_KEY,
  },
];

function resolvePrincipal(): PrincipalView {
  // `null` = never touched this browser (the offline-demo default, admin); `""` = explicitly
  // signed out via `KeyEntry` — those two must not resolve the same way (see key-store.ts).
  const stored = getStoredApiKey();
  const rawKey = stored === null ? DEFAULT_RAW_KEY : stored;
  const record = apiKeysStore.find((k) => k.rawKey === rawKey && !k.revokedAt);
  if (!record) throw new ApiAuthError();
  return { id: record.id, name: record.name, role: record.role };
}

function toSummary(record: FixtureKeyRecord): ApiKeySummary {
  return {
    id: record.id,
    name: record.name,
    role: record.role,
    keyPrefix: record.keyPrefix,
    createdAt: record.createdAt,
    revokedAt: record.revokedAt,
  };
}

// ADR 0013 — no real worker exists in fixture mode, so a triggered request simulates the real
// pending -> running -> succeeded lifecycle on a timer instead of actually executing anything.
// Module-level state, reset on page reload, same convention as `reviewQueueStore` above.
let runRequestsStore: RunRequestStatus[] = [];

// Timings are wider than lib/api/hooks.ts's useRunRequests() 2s poll interval, so each state is
// actually observable by a polling UI (and by tests) rather than skipped between two polls.
function simulateRunRequestProgress(requestId: string): void {
  setTimeout(() => {
    runRequestsStore = runRequestsStore.map((r) =>
      r.requestId === requestId
        ? { ...r, status: "running", updatedAt: new Date().toISOString() }
        : r
    );
  }, 400);
  setTimeout(() => {
    runRequestsStore = runRequestsStore.map((r) =>
      r.requestId === requestId
        ? {
            ...r,
            status: "succeeded",
            runId: SIMULATED_COMPLETION_RUN_ID,
            updatedAt: new Date().toISOString(),
          }
        : r
    );
  }, 3000);
}

export const fixtureApi: ApiClient = {
  async getRuns() {
    const summaries = Object.entries(RUN_DOCUMENTS)
      .map(([id, doc]) => summarizeRun(doc, id))
      .sort((a, b) => (a.startedAt < b.startedAt ? 1 : -1));
    return withLatency(summaries);
  },

  async getRun(id) {
    const document = RUN_DOCUMENTS[id];
    if (!document) throw new ApiNotFoundError(`Run ${id}`);
    return withLatency(document);
  },

  async getCaseEvidence(runId, caseId): Promise<CaseEvidence> {
    const document = RUN_DOCUMENTS[runId];
    if (!document) throw new ApiNotFoundError(`Run ${runId}`);
    const reportCase = (document.cases ?? []).find((c) => c.case_id === caseId);
    if (!reportCase) throw new ApiNotFoundError(`Case ${caseId} in run ${runId}`);

    const rawEvidence = CASE_EVIDENCE_BY_RUN[runId]?.[caseId] as RawEvidence | undefined;
    const testCase = rawEvidence?.test_case;
    const targetOutput = rawEvidence?.target_output ?? null;
    const spans = targetOutput?.trace?.spans;

    // Join findings to this case via evidence_refs: an agent Finding's evidence_refs are
    // "span:<id>" pointing into this case's own trace (the report has no case_execution_id on
    // its case entries to join by id directly — see ADR 0011's "known limitations").
    const spanIds = new Set((spans ?? []).map((s) => s.span_id));
    const findings = (document.findings ?? []).filter((finding) =>
      (finding.evidence_refs ?? []).some((ref) => {
        if (ref === `case:${caseId}`) return true;
        const [kind, value] = ref.split(":");
        return kind === "span" && spanIds.has(value);
      })
    );

    return withLatency({
      caseId,
      runId,
      testCase: testCase
        ? {
            input: testCase.input,
            expected: testCase.expected,
            referenceContexts: testCase.reference_contexts,
            tags: testCase.tags,
            riskLevel: reportCase.risk_level,
          }
        : null,
      targetOutput,
      trace: spans ? { spans } : null,
      results: reportCase.results ?? [],
      findings,
    });
  },

  async getComparison(runId, baselineId) {
    const comparison = COMPARISON_FIXTURES[runId];
    if (!comparison) {
      throw new ApiNotFoundError(`Comparison for run ${runId} against baseline ${baselineId}`);
    }
    return withLatency(comparison);
  },

  async getCertificates() {
    return withLatency(CERTIFICATE_FIXTURES);
  },

  async getCertificate(id) {
    const found = CERTIFICATE_FIXTURES.find((c) => c.id === id);
    if (!found) throw new ApiNotFoundError(`Certificate ${id}`);
    return withLatency(found);
  },

  async getReviewQueue() {
    return withLatency([...reviewQueueStore]);
  },

  async submitAnnotation(caseId, input) {
    if (!roleAtLeast(resolvePrincipal().role, "operator")) throw new ApiAuthError();
    const existing = reviewQueueStore.find((a) => a.subject_id === caseId);
    if (!existing) throw new ApiNotFoundError(`Pending review for case ${caseId}`);
    const updated: HumanAnnotation = {
      ...existing,
      label: input.label,
      reviewer: input.reviewer,
      confidence: input.confidence ?? null,
      created_at: new Date().toISOString(),
    };
    reviewQueueStore = reviewQueueStore.map((a) => (a.subject_id === caseId ? updated : a));
    return withLatency(updated);
  },

  async getPolicies() {
    return withLatency(
      POLICY_FIXTURES.map((p) => ({
        id: p.id,
        projectId: p.project_id,
        name: p.name,
        version: p.version,
        spec: p.spec,
      }))
    );
  },

  async getPolicy(id) {
    const found = POLICY_FIXTURES.find((p) => p.id === id);
    if (!found) throw new ApiNotFoundError(`Policy ${id}`);
    return withLatency({
      id: found.id,
      projectId: found.project_id,
      name: found.name,
      version: found.version,
      spec: found.spec,
    });
  },

  async triggerRun(input: TriggerRunInput) {
    if (!roleAtLeast(resolvePrincipal().role, "operator")) throw new ApiAuthError();
    if (!KNOWN_SUITE_KEYS.has(input.suiteKey)) {
      throw new Error(`suite "${input.suiteKey}" is not registered`);
    }
    const now = new Date().toISOString();
    const requestId = `reqrun_${Math.random().toString(16).slice(2, 10)}`;
    const request: RunRequestStatus = {
      requestId,
      status: "pending",
      suiteKey: input.suiteKey,
      runId: null,
      error: null,
      requestedBy: input.requestedBy ?? "unknown",
      createdAt: now,
      updatedAt: now,
    };
    runRequestsStore = [request, ...runRequestsStore];
    simulateRunRequestProgress(requestId);
    return withLatency(request);
  },

  async getRunRequests() {
    return withLatency([...runRequestsStore]);
  },

  async getMe() {
    return withLatency(resolvePrincipal());
  },

  async getApiKeys() {
    if (!roleAtLeast(resolvePrincipal().role, "admin")) throw new ApiAuthError();
    return withLatency(apiKeysStore.map(toSummary));
  },

  async createApiKey(input: ApiKeyCreateInput) {
    if (!roleAtLeast(resolvePrincipal().role, "admin")) throw new ApiAuthError();
    const suffix = Math.random().toString(36).slice(2, 10);
    const rawKey = `alm_fixture_${suffix}`;
    const record: FixtureKeyRecord = {
      id: `key_fixture_${suffix}`,
      name: input.name,
      role: input.role,
      keyPrefix: rawKey.slice(0, 12),
      createdAt: new Date().toISOString(),
      revokedAt: null,
      rawKey,
    };
    apiKeysStore = [...apiKeysStore, record];
    const created: ApiKeyCreated = { ...toSummary(record), apiKey: rawKey };
    return withLatency(created);
  },

  async revokeApiKey(id: string) {
    if (!roleAtLeast(resolvePrincipal().role, "admin")) throw new ApiAuthError();
    const found = apiKeysStore.find((k) => k.id === id);
    if (!found) throw new ApiNotFoundError(`API key ${id}`);
    if (!found.revokedAt) found.revokedAt = new Date().toISOString();
    apiKeysStore = apiKeysStore.map((k) => (k.id === id ? found : k));
    return withLatency(toSummary(found));
  },

  async getHealthSignals() {
    return withLatency(
      [...HEALTH_SIGNAL_FIXTURES].sort((a, b) => (a.evaluated_at < b.evaluated_at ? 1 : -1))
    );
  },

  async getDriftReports() {
    return withLatency(
      [...DRIFT_REPORT_FIXTURES].sort((a, b) => (a.generated_at < b.generated_at ? 1 : -1))
    );
  },
};
