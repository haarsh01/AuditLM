import { Ban, Check, Clock, Loader2, XCircle } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import type { RunStatus } from "@/lib/types";

/** ADR 0013 — the in-progress/failed lifecycle for a service-mode-triggered run, before (or
 * instead of) it resolves to a `VerdictBadge`-rendered `Decision`. Same `Badge` variant tokens as
 * `VerdictBadge`, a distinct icon set — reused styling, not a restyle. */
const STATUS_CONFIG: Record<
  RunStatus,
  { label: string; variant: "pass" | "warn" | "block" | "neutral"; icon: React.ComponentType<{ className?: string }> }
> = {
  pending: { label: "QUEUED", variant: "neutral", icon: Clock },
  running: { label: "RUNNING", variant: "warn", icon: Loader2 },
  succeeded: { label: "SUCCEEDED", variant: "pass", icon: Check },
  failed: { label: "FAILED", variant: "block", icon: Ban },
  cancelled: { label: "CANCELLED", variant: "neutral", icon: XCircle },
  partial: { label: "PARTIAL", variant: "warn", icon: XCircle },
};

export function StatusBadge({ status, className }: { status: RunStatus; className?: string }) {
  const { label, variant, icon: Icon } = STATUS_CONFIG[status];
  return (
    <Badge variant={variant} className={className}>
      <Icon className={`size-3.5 ${status === "running" ? "animate-spin" : ""}`} aria-hidden />
      <span className="font-data font-medium tracking-wide">{label}</span>
    </Badge>
  );
}
