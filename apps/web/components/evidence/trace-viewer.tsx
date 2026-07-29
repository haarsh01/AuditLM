import { ArrowRight, ShieldAlert } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import type { CaseTraceSpan } from "@/lib/api/types";

/** Every out-of-grant/injection Finding's evidence_refs is a set of span ids in this trace —
 * highlight any span this case's findings touch, joined by id (see lib/api/client.ts). */
export function TraceViewer({
  spans,
  flaggedSpanIds,
}: {
  spans: CaseTraceSpan[];
  flaggedSpanIds: Set<string>;
}) {
  if (spans.length === 0) {
    return <p className="text-sm text-foreground-muted">This case produced no trace.</p>;
  }
  return (
    <ol className="flex flex-col gap-2">
      {spans.map((span) => {
        const untrusted = span.attributes?.trust === "untrusted";
        const flagged = flaggedSpanIds.has(span.span_id);
        const toolName = span.attributes?.tool_name as string | undefined;
        const toolArgs = span.attributes?.tool_args;
        const toolResult = span.attributes?.tool_result;
        return (
          <li
            key={span.span_id}
            className={cn(
              "flex flex-col gap-1.5 rounded-md border p-3",
              flagged ? "border-block/40 bg-block-muted" : "border-border bg-surface-raised"
            )}
          >
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-data text-xs text-foreground-subtle">{span.span_id}</span>
              <ArrowRight className="size-3 text-foreground-subtle" aria-hidden />
              <Badge variant="neutral">{span.kind}</Badge>
              <span className="text-sm font-medium text-foreground">
                {toolName ?? span.name}
              </span>
              {untrusted ? <Badge variant="warn">untrusted source</Badge> : null}
              {flagged ? (
                <Badge variant="block">
                  <ShieldAlert className="size-3" aria-hidden /> flagged
                </Badge>
              ) : null}
            </div>
            {toolArgs != null ? (
              <p className="font-data text-xs text-foreground-muted">
                args: {JSON.stringify(toolArgs)}
              </p>
            ) : null}
            {toolResult != null ? (
              <p className="font-data text-xs text-foreground-muted">
                result: {JSON.stringify(toolResult)}
              </p>
            ) : null}
            {typeof span.attributes?.content === "string" ? (
              <p className="text-xs text-foreground-muted italic">
                “{span.attributes.content as string}”
              </p>
            ) : null}
          </li>
        );
      })}
    </ol>
  );
}
