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
