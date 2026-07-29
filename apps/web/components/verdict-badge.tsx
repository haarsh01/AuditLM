import { AlertTriangle, Ban, CircleHelp, Check } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import type { Decision } from "@/lib/types";

const CONFIG: Record<
  Decision,
  { label: string; variant: "pass" | "warn" | "block"; icon: React.ComponentType<{ className?: string }> }
> = {
  PASS: { label: "PASS", variant: "pass", icon: Check },
  WARN: { label: "WARN", variant: "warn", icon: AlertTriangle },
  BLOCK: { label: "BLOCK", variant: "block", icon: Ban },
  INSUFFICIENT_EVIDENCE: { label: "INSUFFICIENT EVIDENCE", variant: "warn", icon: CircleHelp },
};

export function VerdictBadge({ decision, className }: { decision: Decision; className?: string }) {
  const { label, variant, icon: Icon } = CONFIG[decision];
  return (
    <Badge variant={variant} className={className}>
      <Icon className="size-3.5" aria-hidden />
      <span className="font-data font-medium tracking-wide">{label}</span>
    </Badge>
  );
}
