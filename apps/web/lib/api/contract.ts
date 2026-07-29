/**
 * The frozen shape of `lib/api/`'s seam (ADR 0011). `fixture-client.ts` (default, offline) and
 * `http-client.ts` (live service, ADR 0012) both implement this exact interface; `client.ts`
 * dispatches between them. No hook, screen, or type outside this directory should ever need to
 * change based on which implementation is active.
 */
import type { ComparisonResult, HumanAnnotation, ReportDocument } from "@/lib/types";
import type { CaseEvidence, CertificateSummary, PolicyView, RunSummary } from "@/lib/api/types";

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
}
