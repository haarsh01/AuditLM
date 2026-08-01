/**
 * The frozen shape of `lib/api/`'s seam (ADR 0011). `fixture-client.ts` (default, offline) and
 * `http-client.ts` (live service, ADR 0012) both implement this exact interface; `client.ts`
 * dispatches between them. No hook, screen, or type outside this directory should ever need to
 * change based on which implementation is active.
 */
import type { ComparisonResult, HumanAnnotation, ReportDocument } from "@/lib/types";
import type {
  ApiKeyCreateInput,
  ApiKeyCreated,
  ApiKeySummary,
  CaseEvidence,
  CertificateSummary,
  DriftReport,
  HealthSignal,
  PolicyView,
  PrincipalView,
  RunRequestStatus,
  RunSummary,
  TriggerRunInput,
} from "@/lib/api/types";

export interface ApiClient {
  getRuns(): Promise<RunSummary[]>;
  getRun(id: string): Promise<ReportDocument>;
  getCaseEvidence(runId: string, caseId: string): Promise<CaseEvidence>;
  getComparison(runId: string, baselineId: string): Promise<ComparisonResult>;
  getCertificates(): Promise<CertificateSummary[]>;
  getCertificate(id: string): Promise<CertificateSummary>;
  getReviewQueue(): Promise<HumanAnnotation[]>;
  submitAnnotation(
    caseId: string,
    input: { label: string; reviewer: string; confidence?: number }
  ): Promise<HumanAnnotation>;
  getPolicies(): Promise<PolicyView[]>;
  getPolicy(id: string): Promise<PolicyView>;
  /** ADR 0013 — trigger a server-side run against a pre-registered suite. */
  triggerRun(input: TriggerRunInput): Promise<RunRequestStatus>;
  getRunRequests(): Promise<RunRequestStatus[]>;
  /** ADR 0014 — RBAC: the caller's own identity, and admin-only key management. */
  getMe(): Promise<PrincipalView>;
  getApiKeys(): Promise<ApiKeySummary[]>;
  createApiKey(input: ApiKeyCreateInput): Promise<ApiKeyCreated>;
  revokeApiKey(id: string): Promise<ApiKeySummary>;
  /** ADR 0016 — the production feedback loop's health/drift read surface. */
  getHealthSignals(): Promise<HealthSignal[]>;
  getDriftReports(): Promise<DriftReport[]>;
}
