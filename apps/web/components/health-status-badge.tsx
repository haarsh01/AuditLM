import { AlertTriangle, Ban, Check } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import type { HealthStatus } from "@/lib/api/types";

/** Phase 8 (ADR 0016) — a continuous health/rollback **signal**, never an instruction. Same
 * `Badge` variant tokens `VerdictBadge`/`StatusBadge` already use — reused styling, not a
 * restyle. */
const CONFIG: Record<
  HealthStatus,
  { label: string; variant: "pass" | "warn" | "block"; icon: React.ComponentType<{ className?: string }> }
> = {
  healthy: { label: "HEALTHY", variant: "pass", icon: Check },
  degrading: { label: "DEGRADING", variant: "warn", icon: AlertTriangle },
  rollback_recommended: { label: "ROLLBACK RECOMMENDED", variant: "block", icon: Ban },
};

export function HealthStatusBadge({
  status,
  className,
}: {
  status: HealthStatus;
  className?: string;
}) {
  const { label, variant, icon: Icon } = CONFIG[status];
  return (
    <Badge variant={variant} className={className}>
      <Icon className="size-3.5" aria-hidden />
      <span className="font-data font-medium tracking-wide">{label}</span>
    </Badge>
  );
}
