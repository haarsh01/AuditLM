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
  POLICY_FIXTURES,
  REVIEW_QUEUE_FIXTURE,
  RUN_DOCUMENTS,
} from "@/lib/api/fixtures-data";
import { ApiNotFoundError } from "@/lib/api/errors";
import type { CaseEvidence, CaseTraceSpan } from "@/lib/api/types";
import { summarizeRun } from "@/lib/api/types";
import type { HumanAnnotation, RiskLevel } from "@/lib/types";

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
};
