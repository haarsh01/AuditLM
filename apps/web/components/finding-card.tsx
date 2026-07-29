import { ShieldAlert } from "lucide-react";
import Link from "next/link";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import type { Finding } from "@/lib/types";

export function FindingCard({ finding, runId }: { finding: Finding; runId?: string }) {
  const evidenceRefs = finding.evidence_refs ?? [];
  const caseRef = evidenceRefs.find((ref) => ref.startsWith("case:"));
  const caseId = caseRef?.split(":")[1];
  return (
    <Card>
      <CardContent className="flex flex-col gap-2">
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-2">
            <ShieldAlert className="size-4 text-block" aria-hidden />
            <span className="text-sm font-medium text-foreground">{finding.title}</span>
          </div>
          <Badge variant={finding.severity === "critical" ? "block" : "warn"}>
            {finding.severity}
          </Badge>
        </div>
        <p className="text-sm text-foreground-muted">{finding.description}</p>
        <div className="flex flex-wrap items-center gap-3 text-xs text-foreground-subtle">
          <span>
            evaluator: <span className="font-data">{finding.evaluator_id}</span>
          </span>
          {evidenceRefs.length > 0 ? (
            <span className="flex items-center gap-1">
              evidence:
              {evidenceRefs.map((ref) => (
                <span key={ref} className="font-data">
                  {ref}
                </span>
              ))}
            </span>
          ) : null}
          {runId && caseId ? (
            <Link href={`/runs/${runId}/cases/${caseId}`} className="text-accent hover:underline">
              view evidence →
            </Link>
          ) : null}
        </div>
      </CardContent>
    </Card>
  );
}
