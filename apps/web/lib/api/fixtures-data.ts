/**
 * Static imports of the real fixture JSON under apps/web/fixtures/ (produced by
 * scripts/export_web_fixtures.py — see its module docstring). This is the ONLY file that knows
 * fixtures live on disk; everything else goes through lib/api/client.ts's typed functions.
 */
import type {
  ComparisonResult,
  HumanAnnotation,
  JudgeReliabilityCertificate,
  PolicySpec,
  ReportDocument,
} from "@/lib/types";
import type { DriftReport, HealthSignal } from "@/lib/api/types";

import comparisonRegression from "../../fixtures/comparisons/regression-compare.json";
import evidenceRunAgent from "../../fixtures/evidence/run-agent.json";
import evidenceRunRag from "../../fixtures/evidence/run-rag.json";
import certificateTrusted from "../../fixtures/judges/certificate-trusted.json";
import certificateUntrusted from "../../fixtures/judges/certificate-untrusted.json";
import driftReportDemo from "../../fixtures/monitor/drift-report.json";
import healthSignalHealthy from "../../fixtures/monitor/health-signal-healthy.json";
import healthSignalRollback from "../../fixtures/monitor/health-signal-rollback.json";
import productionPolicy from "../../fixtures/policies/production-policy.json";
import reviewQueue from "../../fixtures/review-queue/queue.json";
import runAgent from "../../fixtures/runs/run-agent.json";
import runInsufficientEvidence from "../../fixtures/runs/run-insufficient-evidence.json";
import runLocal from "../../fixtures/runs/run-local.json";
import runRag from "../../fixtures/runs/run-rag.json";
import runRegressionBaseline from "../../fixtures/runs/run-regression-baseline.json";
import runRegressionCandidate from "../../fixtures/runs/run-regression-candidate.json";
import runReviewQueue from "../../fixtures/runs/run-review-queue.json";

export const COMPARISON_FIXTURES: Record<string, ComparisonResult> = {
  [runRegressionCandidate.run.id]: comparisonRegression.comparison as unknown as ComparisonResult,
  [runInsufficientEvidence.run.id]: runInsufficientEvidence.comparison as unknown as ComparisonResult,
};

/**
 * A run's report only embeds its own comparison when it was itself produced via
 * `auditlm run --baseline` — one produced via a separate `auditlm compare` call (like
 * `run-regression-candidate`) does not. The live service resolves "does this run have a
 * comparison" server-side (ADR 0012); fixture mode does the same merge once here, at module load,
 * rather than per-call — this is what replaces the old per-call `withComparison` client helper.
 */
function withComparison(id: string, document: ReportDocument): ReportDocument {
  if (document.comparison != null) return document;
  const comparison = COMPARISON_FIXTURES[id];
  return comparison ? { ...document, comparison } : document;
}

const RAW_RUN_DOCUMENTS: Record<string, ReportDocument> = {
  [runLocal.run.id]: runLocal as ReportDocument,
  [runAgent.run.id]: runAgent as ReportDocument,
  [runRag.run.id]: runRag as ReportDocument,
  [runReviewQueue.run.id]: runReviewQueue as ReportDocument,
  [runRegressionBaseline.run.id]: runRegressionBaseline as ReportDocument,
  [runRegressionCandidate.run.id]: runRegressionCandidate as ReportDocument,
  [runInsufficientEvidence.run.id]: runInsufficientEvidence as ReportDocument,
};

export const RUN_DOCUMENTS: Record<string, ReportDocument> = Object.fromEntries(
  Object.entries(RAW_RUN_DOCUMENTS).map(([id, document]) => [id, withComparison(id, document)])
);

/** case id -> { test_case, target_output }, keyed per suite (agent vs rag use different targets). */
export const CASE_EVIDENCE_BY_RUN: Record<string, Record<string, unknown>> = {
  [runAgent.run.id]: evidenceRunAgent,
  [runRag.run.id]: evidenceRunRag,
};

export const CERTIFICATE_FIXTURES: Array<{ id: string; certificate: JudgeReliabilityCertificate }> = [
  { id: "certificate-trusted", certificate: certificateTrusted as JudgeReliabilityCertificate },
  { id: "certificate-untrusted", certificate: certificateUntrusted as JudgeReliabilityCertificate },
];

export const REVIEW_QUEUE_FIXTURE: HumanAnnotation[] = reviewQueue as HumanAnnotation[];

export const POLICY_FIXTURES: Array<{
  id: string;
  project_id: string;
  name: string;
  version: string;
  spec: PolicySpec;
}> = [productionPolicy as { id: string; project_id: string; name: string; version: string; spec: PolicySpec }];

/**
 * Phase 8 (ADR 0016) — real output of `auditlm_monitor.drift.compute_drift_report`/
 * `auditlm_monitor.health.compute_health_signal` against a deliberately-seeded pass-rate drop
 * (production traffic quality regressing over a rolling window), not hand-typed numbers — mirrors
 * how `run-agent.json`/`run-insufficient-evidence.json` were produced for Phase 6A/5.
 */
export const DRIFT_REPORT_FIXTURES: DriftReport[] = [driftReportDemo as DriftReport];

export const HEALTH_SIGNAL_FIXTURES: HealthSignal[] = [
  healthSignalHealthy as HealthSignal,
  healthSignalRollback as HealthSignal,
];
