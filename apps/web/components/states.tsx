import { AlertCircle, CircleHelp, Inbox } from "lucide-react";
import { Button } from "@/components/ui/button";

export function LoadingSkeleton({ rows = 4 }: { rows?: number }) {
  return (
    <div className="flex flex-col gap-2" role="status" aria-label="Loading">
      {Array.from({ length: rows }).map((_, i) => (
        <div
          key={i}
          className="h-10 animate-pulse rounded-md bg-surface-raised"
          style={{ animationDelay: `${i * 60}ms` }}
        />
      ))}
      <span className="sr-only">Loading…</span>
    </div>
  );
}

export function EmptyState({
  title,
  description,
  icon: Icon = Inbox,
}: {
  title: string;
  description?: string;
  icon?: React.ComponentType<{ className?: string }>;
}) {
  return (
    <div className="flex flex-col items-center gap-2 rounded-lg border border-dashed border-border py-14 text-center">
      <Icon className="size-6 text-foreground-subtle" aria-hidden />
      <p className="text-sm font-medium text-foreground">{title}</p>
      {description ? (
        <p className="max-w-sm text-sm text-foreground-muted">{description}</p>
      ) : null}
    </div>
  );
}

export function ErrorState({
  message,
  onRetry,
}: {
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div
      role="alert"
      className="flex flex-col items-center gap-3 rounded-lg border border-block/30 bg-block-muted py-10 text-center"
    >
      <AlertCircle className="size-5 text-block" aria-hidden />
      <p className="max-w-md text-sm text-foreground">{message}</p>
      {onRetry ? (
        <Button variant="outline" size="sm" onClick={onRetry}>
          Retry
        </Button>
      ) : null}
    </div>
  );
}

/** Amber, informative — never scary red — matching Phase 5's power gate: names the shortfall and
 * the "add N cases" guidance rather than reading as a failure. */
export function InsufficientEvidencePanel({
  metric,
  slice,
  power,
  additionalCasesNeeded,
}: {
  metric: string;
  slice?: string;
  power: number;
  additionalCasesNeeded?: number | null;
}) {
  return (
    <div className="flex items-start gap-3 rounded-lg border border-warn/30 bg-warn-muted p-4">
      <CircleHelp className="mt-0.5 size-5 shrink-0 text-warn" aria-hidden />
      <div className="flex flex-col gap-1">
        <p className="text-sm font-medium text-foreground">
          Insufficient evidence{slice ? ` on the "${slice}" slice` : ""} for {metric}
        </p>
        <p className="text-sm text-foreground-muted">
          Measured power is <span className="font-data">{(power * 100).toFixed(0)}%</span> —
          below the target needed to trust this result either way.
          {additionalCasesNeeded != null
            ? ` Add roughly ${additionalCasesNeeded} more case${
                additionalCasesNeeded === 1 ? "" : "s"
              } to this slice before relying on it for a release decision.`
            : ""}
        </p>
      </div>
    </div>
  );
}
