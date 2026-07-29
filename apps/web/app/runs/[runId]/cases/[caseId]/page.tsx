"use client";

import { ArrowRight } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useMemo } from "react";
import { ClaimsTable, type RagClaim } from "@/components/evidence/claims-table";
import { JsonBlock } from "@/components/evidence/json-block";
import { TraceViewer } from "@/components/evidence/trace-viewer";
import { FindingCard } from "@/components/finding-card";
import { MonoId } from "@/components/mono-id";
import { RiskLevelPill } from "@/components/status-pill";
import { ErrorState, LoadingSkeleton } from "@/components/states";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useCaseEvidence } from "@/lib/api/hooks";
import { formatNumber } from "@/lib/format";

export default function CaseEvidencePage() {
  const params = useParams<{ runId: string; caseId: string }>();
  const { data: evidence, isLoading, isError, refetch } = useCaseEvidence(
    params.runId,
    params.caseId
  );

  const ragClaims = useMemo(() => {
    const claimsResult = evidence?.results.find(
      (r) => Array.isArray((r.metadata as { claims?: unknown })?.claims)
    );
    return (claimsResult?.metadata as { claims?: RagClaim[] } | undefined)?.claims ?? null;
  }, [evidence]);

  const flaggedSpanIds = useMemo(() => {
    const ids = new Set<string>();
    for (const finding of evidence?.findings ?? []) {
      for (const ref of finding.evidence_refs ?? []) {
        const [kind, value] = ref.split(":");
        if (kind === "span") ids.add(value);
      }
    }
    return ids;
  }, [evidence]);

  if (isLoading) return <LoadingSkeleton rows={6} />;
  if (isError || !evidence) {
    return <ErrorState message="Could not load evidence for this case." onRetry={() => refetch()} />;
  }

  return (
    <div className="flex flex-col gap-6">
      <div className="flex items-center gap-2 text-sm text-foreground-muted">
        <Link href="/runs" className="hover:text-foreground">
          Runs
        </Link>
        <span>/</span>
        <Link href={`/runs/${evidence.runId}`} className="hover:text-foreground">
          <MonoId id={evidence.runId} />
        </Link>
        <span>/</span>
        <span className="font-data text-foreground">{evidence.caseId}</span>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        {evidence.testCase ? <RiskLevelPill risk={evidence.testCase.riskLevel} /> : null}
        {evidence.testCase?.tags.map((tag) => (
          <Badge key={tag} variant="neutral">
            {tag}
          </Badge>
        ))}
      </div>

      {evidence.findings.length > 0 ? (
        <div className="flex flex-col gap-2">
          {evidence.findings.map((finding) => (
            <div key={finding.id} className="flex flex-col gap-2">
              <FindingCard finding={finding} />
              {Array.isArray((finding.metadata as { provenance_chain?: string[] })?.provenance_chain) ? (
                <p className="flex flex-wrap items-center gap-1.5 pl-1 font-data text-xs text-foreground-subtle">
                  Provenance chain:
                  {(
                    (finding.metadata as { provenance_chain?: string[] }).provenance_chain ?? []
                  ).map((spanId, i, arr) => (
                    <span key={spanId} className="flex items-center gap-1.5">
                      <span className="rounded-sm bg-surface-sunken px-1.5 py-0.5">{spanId}</span>
                      {i < arr.length - 1 ? <ArrowRight className="size-3" /> : null}
                    </span>
                  ))}
                </p>
              ) : null}
            </div>
          ))}
        </div>
      ) : null}

      <Tabs defaultValue="io">
        <TabsList>
          <TabsTrigger value="io">Input / Output</TabsTrigger>
          {evidence.trace ? <TabsTrigger value="trace">Trace</TabsTrigger> : null}
          {ragClaims ? <TabsTrigger value="claims">Claim attribution</TabsTrigger> : null}
          <TabsTrigger value="scores">Scores</TabsTrigger>
        </TabsList>

        <TabsContent value="io">
          <div className="grid gap-4 md:grid-cols-2">
            <Card>
              <CardHeader>
                <CardTitle>Input</CardTitle>
              </CardHeader>
              <CardContent>
                <JsonBlock value={evidence.testCase?.input ?? "not available for this run"} />
              </CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle>Target output</CardTitle>
              </CardHeader>
              <CardContent>
                <JsonBlock value={evidence.targetOutput ?? "not available for this run"} />
              </CardContent>
            </Card>
            {evidence.testCase && evidence.testCase.referenceContexts.length > 0 ? (
              <Card className="md:col-span-2">
                <CardHeader>
                  <CardTitle>Reference contexts</CardTitle>
                </CardHeader>
                <CardContent className="flex flex-col gap-2">
                  {evidence.testCase.referenceContexts.map((ctx, i) => (
                    <p key={i} className="rounded-md bg-surface-sunken p-2 text-sm text-foreground-muted">
                      {ctx}
                    </p>
                  ))}
                </CardContent>
              </Card>
            ) : null}
          </div>
        </TabsContent>

        {evidence.trace ? (
          <TabsContent value="trace">
            <TraceViewer spans={evidence.trace.spans} flaggedSpanIds={flaggedSpanIds} />
          </TabsContent>
        ) : null}

        {ragClaims ? (
          <TabsContent value="claims">
            <ClaimsTable claims={ragClaims} />
          </TabsContent>
        ) : null}

        <TabsContent value="scores">
          <div className="flex flex-col gap-2">
            {evidence.results.map((result) => (
              <Card key={result.evaluator_id}>
                <CardContent className="flex flex-col gap-1">
                  <div className="flex items-center justify-between">
                    <span className="font-data text-sm text-foreground">{result.evaluator_id}</span>
                    <Badge variant={result.value === false ? "block" : result.value ? "pass" : "neutral"}>
                      {String(result.value ?? result.status)}
                    </Badge>
                  </div>
                  <p className="text-sm text-foreground-muted">{result.rationale}</p>
                  {result.normalized_score != null ? (
                    <p className="font-data text-xs text-foreground-subtle">
                      score: {formatNumber(result.normalized_score, 2)}
                    </p>
                  ) : null}
                </CardContent>
              </Card>
            ))}
          </div>
        </TabsContent>
      </Tabs>
    </div>
  );
}
