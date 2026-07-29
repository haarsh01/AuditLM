/**
 * The Phase 6B implementation of the `lib/api/` seam (ADR 0011/0012): real HTTP calls against the
 * FastAPI service. Active whenever `NEXT_PUBLIC_API_BASE_URL` is set — see `client.ts` for the
 * dispatch. Every function here does the same job `fixture-client.ts`'s counterpart does: return
 * exactly the shape `lib/api/contract.ts::ApiClient` promises, snake_case-JSON-in,
 * camelCase-object-out where the two conventions differ (ADR 0012's `RunSummary`/`CaseEvidence`/
 * `Policy`); everywhere the backend reuses a schema `lib/types/generated/` already matches
 * (`ReportDocument`, `ComparisonResult`, `HumanAnnotation`, the certificate wrapper), the response
 * is returned as-is.
 *
 * `NEXT_PUBLIC_API_TOKEN`, when set, is sent as the bearer token on the one write endpoint
 * (`submitAnnotation`). Baked into the client bundle like any `NEXT_PUBLIC_*` var — fine for the
 * single-organization/local/demo posture ADR 0012 documents, not a substitute for real browser
 * auth in a multi-tenant deployment.
 */
import type { ApiClient } from "@/lib/api/contract";
import { ApiNotFoundError } from "@/lib/api/errors";
import type { CaseEvidence } from "@/lib/api/types";
import type { PolicyView, RunSummary } from "@/lib/api/types";
import type { ComparisonResult, HumanAnnotation, ReportDocument } from "@/lib/types";

const BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL ?? "";

interface RawRunSummary {
  id: string;
  suite_id: string;
  status: RunSummary["status"];
  decision: RunSummary["decision"];
  started_at: string;
  completed_at: string | null;
  case_count: number;
  pass_count: number;
  fail_count: number;
  abstained_count: number;
  critical_finding_count: number;
  has_comparison: boolean;
  has_untrusted_judge: boolean;
}

interface RawPaginatedRuns {
  items: RawRunSummary[];
  total: number;
  page: number;
  page_size: number;
}

interface RawCaseEvidence {
  case_id: string;
  run_id: string;
  test_case: {
    input: Record<string, unknown>;
    expected: Record<string, unknown>;
    reference_contexts: string[];
    tags: string[];
    risk_level: CaseEvidence["testCase"] extends { riskLevel: infer R } ? R : never;
  } | null;
  target_output: Record<string, unknown> | null;
  trace: CaseEvidence["trace"] | null;
  results: CaseEvidence["results"];
  findings: CaseEvidence["findings"];
}

interface RawPolicy {
  id: string;
  project_id: string;
  name: string;
  version: string;
  spec: PolicyView["spec"];
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${BASE_URL}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
  });
  if (response.status === 404) {
    throw new ApiNotFoundError(path);
  }
  if (!response.ok) {
    throw new Error(`AuditLM API request to ${path} failed: ${response.status}`);
  }
  return (await response.json()) as T;
}

function toRunSummary(raw: RawRunSummary): RunSummary {
  return {
    id: raw.id,
    suiteId: raw.suite_id,
    status: raw.status,
    decision: raw.decision,
    startedAt: raw.started_at,
    completedAt: raw.completed_at,
    caseCount: raw.case_count,
    passCount: raw.pass_count,
    failCount: raw.fail_count,
    abstainedCount: raw.abstained_count,
    criticalFindingCount: raw.critical_finding_count,
    hasComparison: raw.has_comparison,
    hasUntrustedJudge: raw.has_untrusted_judge,
  };
}

function toCaseEvidence(raw: RawCaseEvidence): CaseEvidence {
  return {
    caseId: raw.case_id,
    runId: raw.run_id,
    testCase: raw.test_case
      ? {
          input: raw.test_case.input,
          expected: raw.test_case.expected,
          referenceContexts: raw.test_case.reference_contexts,
          tags: raw.test_case.tags,
          riskLevel: raw.test_case.risk_level,
        }
      : null,
    targetOutput: raw.target_output,
    trace: raw.trace,
    results: raw.results,
    findings: raw.findings,
  };
}

function toPolicyView(raw: RawPolicy): PolicyView {
  return { id: raw.id, projectId: raw.project_id, name: raw.name, version: raw.version, spec: raw.spec };
}

function authHeaders(): Record<string, string> {
  const token = process.env.NEXT_PUBLIC_API_TOKEN;
  return token ? { Authorization: `Bearer ${token}` } : {};
}

export const httpApi: ApiClient = {
  async getRuns() {
    const page = await request<RawPaginatedRuns>("/runs?page_size=200");
    return page.items.map(toRunSummary);
  },

  async getRun(id) {
    return request<ReportDocument>(`/runs/${encodeURIComponent(id)}`);
  },

  async getCaseEvidence(runId, caseId) {
    const raw = await request<RawCaseEvidence>(
      `/runs/${encodeURIComponent(runId)}/cases/${encodeURIComponent(caseId)}`
    );
    return toCaseEvidence(raw);
  },

  async getComparison(runId, baselineId) {
    return request<ComparisonResult>(
      `/runs/${encodeURIComponent(runId)}/comparison?baseline=${encodeURIComponent(baselineId)}`
    );
  },

  async getCertificates() {
    return request("/judges/certificates");
  },

  async getCertificate(id) {
    return request(`/judges/certificates/${encodeURIComponent(id)}`);
  },

  async getReviewQueue() {
    return request<HumanAnnotation[]>("/review-queue");
  },

  async submitAnnotation(caseId, input) {
    return request<HumanAnnotation>(`/review-queue/${encodeURIComponent(caseId)}`, {
      method: "POST",
      headers: authHeaders(),
      body: JSON.stringify(input),
    });
  },

  async getPolicies() {
    const raw = await request<RawPolicy[]>("/policies");
    return raw.map(toPolicyView);
  },

  async getPolicy(id) {
    const raw = await request<RawPolicy>(`/policies/${encodeURIComponent(id)}`);
    return toPolicyView(raw);
  },
};
