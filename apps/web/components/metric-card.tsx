import { Card, CardContent } from "@/components/ui/card";
import { cn } from "@/lib/utils";

export function MetricCard({
  label,
  value,
  status,
  detail,
}: {
  label: string;
  value: string;
  status?: "pass" | "warn" | "block" | "neutral";
  detail?: string;
}) {
  return (
    <Card>
      <CardContent className="flex flex-col gap-1.5">
        <span className="text-xs font-medium text-foreground-subtle">{label}</span>
        <span
          className={cn(
            "font-data text-2xl font-medium",
            status === "pass" && "text-pass",
            status === "warn" && "text-warn",
            status === "block" && "text-block",
            (!status || status === "neutral") && "text-foreground"
          )}
        >
          {value}
        </span>
        {detail ? <span className="text-xs text-foreground-muted">{detail}</span> : null}
      </CardContent>
    </Card>
  );
}
