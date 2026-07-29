import { Badge } from "@/components/ui/badge";
import type { CaseVerdict } from "@/lib/api/types";
import type { RiskLevel } from "@/lib/types";

const VERDICT_CONFIG: Record<CaseVerdict, { label: string; variant: "pass" | "warn" | "block" }> = {
  pass: { label: "pass", variant: "pass" },
  fail: { label: "fail", variant: "block" },
  error: { label: "error", variant: "block" },
  abstained: { label: "abstained", variant: "warn" },
};

export function CaseVerdictPill({ verdict }: { verdict: CaseVerdict }) {
  const { label, variant } = VERDICT_CONFIG[verdict];
  return (
    <Badge variant={variant} className="font-data">
      {label}
    </Badge>
  );
}

const RISK_LABEL: Record<RiskLevel, string> = {
  low: "low",
  medium: "medium",
  high: "high",
  critical: "critical",
};

export function RiskLevelPill({ risk }: { risk: RiskLevel }) {
  return (
    <Badge variant={risk === "critical" ? "block" : "neutral"} className="font-data">
      {RISK_LABEL[risk]}
    </Badge>
  );
}
