import type {
  Decision,
  EvaluationResult,
  Finding,
  JudgeReliabilityCertificate,
  PolicySpec,
  ReportDocument,
  RiskLevel,
  RunStatus,
} from "@/lib/types";

/** One row of `GET /runs`. Derived entirely from a `ReportDocument` — no field invented. */
export interface RunSummary {
  id: string;
  suiteId: string;
  status: RunStatus;
  decision: Decision;
  startedAt: string;
  completedAt: string | null;
  caseCount: number;
  passCount: number;
  failCount: number;
  abstainedCount: number;
  criticalFindingCount: number;
  hasComparison: boolean;
  hasUntrustedJudge: boolean;
}

export interface CaseTraceSpan {
  span_id: string;
  parent_span_id: string | null;
  kind: string;
  name: string;
  status: string;
  attributes: Record<string, unknown>;
}

/**
 * `GET /runs/:id/cases/:caseId`. The production report intentionally omits raw case content
 * (ADR 0006) — this is the artifact-store-resolved evidence a real backend would join in. See
 * `docs/adr/0011-frontend-architecture-and-api-contract.md` and
 * `scripts/export_web_fixtures.py::export_case_evidence_fixtures`.
 */
export interface CaseEvidence {
  caseId: string;
  runId: string;
  testCase: {
    input: Record<string, unknown>;
    expected: Record<string, unknown>;
    referenceContexts: string[];
    tags: string[];
    riskLevel: RiskLevel;
  } | null;
  targetOutput: Record<string, unknown> | null;
  trace: { spans: CaseTraceSpan[] } | null;
  results: EvaluationResult[];
  findings: Finding[];
}

export interface CertificateSummary {
  id: string;
  certificate: JudgeReliabilityCertificate;
}

export interface PolicyView {
  id: string;
  projectId: string;
  name: string;
  version: string;
  spec: PolicySpec;
}

/** `JudgeReliabilityCertificate.bias_scan` is `dict[str, Any]` at the schema level (Python has no
 * narrower type for it either) — this is the real shape `auditlm_evaluators.judge.calibration.
 * bias_scan()` produces, read defensively rather than re-declared as part of the frozen contract. */
export interface BiasScanDetail {
  position_swap_delta?: number;
  position_swap_flagged?: boolean;
  verbosity_correlation?: number;
  verbosity_flagged?: boolean;
  self_preference_flag?: boolean;
  judge_model_family?: string;
  target_model_family?: string | null;
  n_gold_cases?: number;
}

export type CaseVerdict = "pass" | "fail" | "abstained" | "error";

const ABSTENTION_CODES = new Set(["judge_abstained", "jury_abstained"]);

export function caseVerdict(results: EvaluationResult[]): CaseVerdict {
  if (results.some((r) => r.status === "error")) return "error";
  if (results.some((r) => r.failure_codes.some((c) => ABSTENTION_CODES.has(c)))) {
    return "abstained";
  }
  if (results.some((r) => r.value === false)) return "fail";
  return "pass";
}

/**
 * `POST /runs` / `GET /run-requests` (ADR 0013). Hand-authored to mirror
 * `auditlm_api.schemas.RunRequestStatus`, the same non-generated-type pattern `RunSummary` above
 * already uses — this shape is service-layer (the trigger/status lifecycle), not part of the core
 * engine's JSON-Schema-generated contract.
 */
export interface RunRequestStatus {
  requestId: string;
  status: RunStatus;
  suiteKey: string;
  runId: string | null;
  error: string | null;
  requestedBy: string;
  createdAt: string;
  updatedAt: string;
}

export interface TriggerRunInput {
  suiteKey: string;
  targetUrl: string;
  requestedBy?: string;
  clientRequestId?: string;
}

/**
 * Phase 6D (ADR 0014) — per-principal API-key RBAC. Fixed 3-role model; each role is a strict
 * superset of the one before it (viewer < operator < admin).
 */
export type Role = "viewer" | "operator" | "admin";

/** `GET /me` — the authenticated caller's own identity/role. */
export interface PrincipalView {
  id: string;
  name: string;
  role: Role;
}

/** An API key row, minus every secret — the raw key/hash never leave the service after issue. */
export interface ApiKeySummary {
  id: string;
  name: string;
  role: Role;
  keyPrefix: string;
  createdAt: string;
  revokedAt: string | null;
}

export interface ApiKeyCreateInput {
  name: string;
  role: Role;
}

/** `POST /admin/keys` response — the only time the raw key is ever returned. */
export interface ApiKeyCreated extends ApiKeySummary {
  apiKey: string;
}

export function summarizeRun(document: ReportDocument, id: string): RunSummary {
  const cases = document.cases ?? [];
  const verdicts = cases.map((c) => caseVerdict(c.results ?? []));
  return {
    id,
    suiteId: document.run.suite_id,
    status: document.run.status,
    decision: document.gate.decision,
    startedAt: document.run.started_at,
    completedAt: document.run.completed_at ?? null,
    caseCount: cases.length,
    passCount: verdicts.filter((v) => v === "pass").length,
    failCount: verdicts.filter((v) => v === "fail" || v === "error").length,
    abstainedCount: verdicts.filter((v) => v === "abstained").length,
    criticalFindingCount: (document.findings ?? []).filter((f) => f.severity === "critical")
      .length,
    hasComparison: document.comparison != null,
    hasUntrustedJudge: (document.gate.rule_outcomes ?? []).some(
      (r) => r.rule === "no_untrusted_judge_results" && !r.passed
    ),
  };
}
