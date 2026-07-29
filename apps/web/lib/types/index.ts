/**
 * Hand-written re-export barrel — routing only, no data shapes defined here. Every type this file
 * exports is generated (pnpm generate:types) from schemas/generated/*.schema.json.
 *
 * report-document.ts embeds its own copies of ComparisonResult/MetricComparison/SliceComparison
 * (Pydantic inlines nested model defs per JSON Schema document), so a wildcard `export *` across
 * both files would collide. This barrel re-exports the report-document.ts copies (what a real API
 * response actually nests) under their own names, and aliases the standalone comparison-result.ts
 * copies with a `Standalone` prefix (kept for schema fidelity/documentation; unused elsewhere in
 * this app since every real comparison fixture arrives embedded in a ReportDocument).
 */
export type {
  ReportDocument,
  ReportRun,
  ReportManifest,
  ReportCase,
  EvaluationResult,
  Finding,
  ComparisonResult,
  MetricComparison,
  SliceComparison,
  ReportGate,
  RuleOutcome,
  RunStatus,
  RiskLevel,
  EvaluationStatus,
  Decision,
} from "./generated/report-document";

export type {
  ComparisonResult as StandaloneComparisonResult,
  MetricComparison as StandaloneMetricComparison,
  SliceComparison as StandaloneSliceComparison,
} from "./generated/comparison-result";

export type {
  JudgeReliabilityCertificate,
  BiasScan,
  ArtifactRef,
} from "./generated/judge-reliability-certificate";

export type { HumanAnnotation } from "./generated/human-annotation";

export type {
  PolicySpec,
  HardBlockRule,
  RequirementRule,
  RegressionRule,
  PowerRule,
  Comparator,
} from "./generated/policy-spec";
