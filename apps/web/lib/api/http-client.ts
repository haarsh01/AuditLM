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
 * Phase 6D (ADR 0014): every request — reads included, not just writes — now carries the caller's
 * own API key (`key-store.ts`, entered once via `KeyEntry` and kept in `localStorage`) as the
 * bearer token; the old build-time `NEXT_PUBLIC_API_TOKEN` shared secret is gone.
 */
import type { ApiClient } from "@/lib/api/contract";
import { ApiAuthError, ApiNotFoundError } from "@/lib/api/errors";
import { getStoredApiKey } from "@/lib/api/key-store";
import type { CaseEvidence } from "@/lib/api/types";
import type {
  ApiKeySummary,
  DriftReport,
  HealthSignal,
  PolicyView,
  PrincipalView,
  RunRequestStatus,
  RunSummary,
  TriggerRunInput,
} from "@/lib/api/types";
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

interface RawRunRequestStatus {
  request_id: string;
  status: RunRequestStatus["status"];
  suite_key: string;
  run_id: string | null;
  error: string | null;
  requested_by: string;
  created_at: string;
  updated_at: string;
}

interface RawPrincipal {
  id: string;
  name: string;
  role: PrincipalView["role"];
}

interface RawApiKeySummary {
  id: string;
  name: string;
  role: ApiKeySummary["role"];
  key_prefix: string;
  created_at: string;
  revoked_at: string | null;
}

interface RawApiKeyCreated extends RawApiKeySummary {
  api_key: string;
}

function authHeaders(): Record<string, string> {
  const key = getStoredApiKey();
  return key ? { Authorization: `Bearer ${key}` } : {};
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${BASE_URL}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...authHeaders(), ...(init?.headers ?? {}) },
  });
  if (response.status === 401 || response.status === 403) {
    throw new ApiAuthError();
  }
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

function toRunRequestStatus(raw: RawRunRequestStatus): RunRequestStatus {
  return {
    requestId: raw.request_id,
    status: raw.status,
    suiteKey: raw.suite_key,
    runId: raw.run_id,
    error: raw.error,
    requestedBy: raw.requested_by,
    createdAt: raw.created_at,
    updatedAt: raw.updated_at,
  };
}

function toPrincipalView(raw: RawPrincipal): PrincipalView {
  return { id: raw.id, name: raw.name, role: raw.role };
}

function toApiKeySummary(raw: RawApiKeySummary): ApiKeySummary {
  return {
    id: raw.id,
    name: raw.name,
    role: raw.role,
    keyPrefix: raw.key_prefix,
    createdAt: raw.created_at,
    revokedAt: raw.revoked_at,
  };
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

  async triggerRun(input: TriggerRunInput) {
    const raw = await request<RawRunRequestStatus>("/runs", {
      method: "POST",
      body: JSON.stringify({
        suite_key: input.suiteKey,
        target_url: input.targetUrl,
        requested_by: input.requestedBy,
        client_request_id: input.clientRequestId,
      }),
    });
    return toRunRequestStatus(raw);
  },

  async getRunRequests() {
    const raw = await request<RawRunRequestStatus[]>("/run-requests");
    return raw.map(toRunRequestStatus);
  },

  async getMe() {
    const raw = await request<RawPrincipal>("/me");
    return toPrincipalView(raw);
  },

  async getApiKeys() {
    const raw = await request<RawApiKeySummary[]>("/admin/keys");
    return raw.map(toApiKeySummary);
  },

  async createApiKey(input) {
    const raw = await request<RawApiKeyCreated>("/admin/keys", {
      method: "POST",
      body: JSON.stringify({ name: input.name, role: input.role }),
    });
    return { ...toApiKeySummary(raw), apiKey: raw.api_key };
  },

  async revokeApiKey(id) {
    const raw = await request<RawApiKeySummary>(`/admin/keys/${encodeURIComponent(id)}`, {
      method: "DELETE",
    });
    return toApiKeySummary(raw);
  },

  async getHealthSignals() {
    return request<HealthSignal[]>("/health-signals");
  },

  async getDriftReports() {
    return request<DriftReport[]>("/drift-reports");
  },
};
