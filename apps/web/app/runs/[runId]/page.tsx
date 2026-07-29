"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { ArrowRight } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useMemo } from "react";
import { DataTable } from "@/components/data-table";
import { FindingCard } from "@/components/finding-card";
import { MetricCard } from "@/components/metric-card";
import { MonoId } from "@/components/mono-id";
import { RuleOutcomeList } from "@/components/rule-outcome-list";
import { CaseVerdictPill, RiskLevelPill } from "@/components/status-pill";
import { ErrorState, LoadingSkeleton } from "@/components/states";
import { Button } from "@/components/ui/button";
import { Card, CardHeader, CardTitle } from "@/components/ui/card";
import { VerdictBadge } from "@/components/verdict-badge";
import { useRun } from "@/lib/api/hooks";
import { caseVerdict } from "@/lib/api/types";
import { formatDateTime, formatPercent } from "@/lib/format";
import type { ReportCase } from "@/lib/types";

interface EvaluatorAggregate {
  evaluatorId: string;
  total: number;
  passed: number;
}

function aggregateByEvaluator(cases: ReportCase[]): EvaluatorAggregate[] {
  const byEvaluator = new Map<string, EvaluatorAggregate>();
  for (const c of cases) {
    for (const result of c.results ?? []) {
      const entry = byEvaluator.get(result.evaluator_id) ?? {
        evaluatorId: result.evaluator_id,
        total: 0,
        passed: 0,
      };
      entry.total += 1;
      if (result.value === true) entry.passed += 1;
      byEvaluator.set(result.evaluator_id, entry);
    }
  }
  return Array.from(byEvaluator.values());
}

function aggregateCost(cases: ReportCase[]): { costUsd: number; tokens: number } | null {
  let costUsd = 0;
  let tokens = 0;
  let found = false;
  for (const c of cases) {
    for (const result of c.results ?? []) {
      const usage = (result.metadata as { usage?: Record<string, number> } | undefined)?.usage;
      if (usage) {
        found = true;
        costUsd += usage.cost_usd ?? 0;
        tokens += (usage.input_tokens ?? 0) + (usage.output_tokens ?? 0);
      }
    }
  }
  return found ? { costUsd, tokens } : null;
}

const caseColumns: ColumnDef<ReportCase, unknown>[] = [
  {
    accessorKey: "case_id",
    header: "Case",
    cell: ({ row }) => <MonoId id={row.original.case_id} />,
  },
  {
    id: "verdict",
    header: "Verdict",
    cell: ({ row }) => <CaseVerdictPill verdict={caseVerdict(row.original.results ?? [])} />,
  },
  {
    accessorKey: "risk_level",
    header: "Risk",
    cell: ({ row }) => <RiskLevelPill risk={row.original.risk_level} />,
  },
  {
    id: "evaluators",
    header: "Evaluators",
    cell: ({ row }) => (
      <span className="font-data text-xs text-foreground-muted">
        {(row.original.results ?? []).map((r) => r.evaluator_id).join(", ")}
      </span>
    ),
  },
];

export default function RunDetailPage() {
  const params = useParams<{ runId: string }>();
  const router = useRouter();
  const { data: document, isLoading, isError, refetch } = useRun(params.runId);

  const evaluatorAggregates = useMemo(
    () => (document ? aggregateByEvaluator(document.cases ?? []) : []),
    [document]
  );
  const cost = useMemo(() => (document ? aggregateCost(document.cases ?? []) : null), [document]);
  const criticalFindings = useMemo(
    () => (document?.findings ?? []).filter((f) => f.severity === "critical"),
    [document]
  );

  if (isLoading) return <LoadingSkeleton rows={8} />;
  if (isError || !document) {
    return <ErrorState message="Could not load this run." onRetry={() => refetch()} />;
  }

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex flex-col gap-1.5">
          <div className="flex items-center gap-2 text-sm text-foreground-muted">
            <Link href="/runs" className="hover:text-foreground">
              Runs
            </Link>
            <span>/</span>
            <MonoId id={document.run.id} />
          </div>
          <div className="flex items-center gap-3">
            <VerdictBadge decision={document.gate.decision} />
            <span className="text-sm text-foreground-muted">{document.run.suite_id}</span>
          </div>
          <p className="text-xs text-foreground-subtle">
            started {formatDateTime(document.run.started_at)}
            {document.run.completed_at ? ` · completed ${formatDateTime(document.run.completed_at)}` : ""}
          </p>
        </div>
        {document.comparison ? (
          <Button
            variant="outline"
            onClick={() =>
              router.push(`/runs/${document.run.id}/compare?baseline=${document.comparison?.baseline_run_id}`)
            }
          >
            View comparison <ArrowRight className="size-3.5" />
          </Button>
        ) : null}
      </div>

      {(document.gate.reasons?.length ?? 0) > 0 ? (
        <ul className="flex flex-col gap-1 rounded-lg border border-border bg-surface-raised p-3 text-sm text-foreground-muted">
          {document.gate.reasons?.map((reason, i) => (
            <li key={i}>· {reason}</li>
          ))}
        </ul>
      ) : null}

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
        <MetricCard
          label="Cases"
          value={String(document.cases?.length ?? 0)}
          detail={`${document.run.status}`}
        />
        {evaluatorAggregates.map((agg) => {
          const rate = agg.total > 0 ? agg.passed / agg.total : null;
          return (
            <MetricCard
              key={agg.evaluatorId}
              label={agg.evaluatorId}
              value={formatPercent(rate, 0)}
              status={rate == null ? "neutral" : rate === 1 ? "pass" : rate === 0 ? "block" : "warn"}
              detail={`${agg.passed}/${agg.total} cases`}
            />
          );
        })}
        {cost ? (
          <MetricCard
            label="Judge cost"
            value={`$${cost.costUsd.toFixed(4)}`}
            detail={`${cost.tokens} tokens`}
          />
        ) : null}
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Policy rule outcomes</CardTitle>
        </CardHeader>
        <RuleOutcomeList outcomes={document.gate.rule_outcomes ?? []} />
      </Card>

      {criticalFindings.length > 0 ? (
        <div className="flex flex-col gap-3">
          <h2 className="text-sm font-medium text-foreground-muted">
            Critical findings ({criticalFindings.length})
          </h2>
          <div className="flex flex-col gap-2">
            {criticalFindings.map((finding) => (
              <FindingCard key={finding.id} finding={finding} runId={document.run.id} />
            ))}
          </div>
        </div>
      ) : null}

      <div className="flex flex-col gap-3">
        <h2 className="text-sm font-medium text-foreground-muted">Cases</h2>
        <DataTable
          columns={caseColumns}
          data={document.cases ?? []}
          getRowId={(row) => row.case_id}
          onRowClick={(row) => router.push(`/runs/${document.run.id}/cases/${row.case_id}`)}
          emptyTitle="No cases recorded for this run"
        />
      </div>
    </div>
  );
}
