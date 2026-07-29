"use client";

import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { ComparisonChart } from "@/components/comparison-chart";
import { MonoId } from "@/components/mono-id";
import { InsufficientEvidencePanel, ErrorState, LoadingSkeleton } from "@/components/states";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useComparison } from "@/lib/api/hooks";
import { formatDelta, formatNumber, formatPercent } from "@/lib/format";
import type { MetricComparison } from "@/lib/types";

function MetricRow({ label, metric }: { label: string; metric: MetricComparison }) {
  const regressed = metric.statistically_significant && metric.delta < 0;
  return (
    <TableRow>
      <TableCell className="font-data text-sm">{label}</TableCell>
      <TableCell className="font-data text-xs text-foreground-muted">{metric.n}</TableCell>
      <TableCell className={`font-data text-sm ${regressed ? "text-block" : ""}`}>
        {formatDelta(metric.delta)}
      </TableCell>
      <TableCell className="font-data text-xs text-foreground-muted">
        [{formatNumber(metric.ci_low, 3)}, {formatNumber(metric.ci_high, 3)}]
      </TableCell>
      <TableCell className="font-data text-xs text-foreground-muted">
        {formatNumber(metric.corrected_p_value, 4)}
      </TableCell>
      <TableCell>
        <Badge variant={metric.statistically_significant ? (metric.delta < 0 ? "block" : "pass") : "neutral"}>
          {metric.statistically_significant ? "significant" : "not significant"}
        </Badge>
      </TableCell>
      <TableCell>
        <Badge variant={metric.sufficient_power ? "pass" : "warn"}>
          {formatPercent(metric.power, 0)} power
        </Badge>
      </TableCell>
    </TableRow>
  );
}

export default function ComparisonPage() {
  const params = useParams<{ runId: string }>();
  const searchParams = useSearchParams();
  const baseline = searchParams.get("baseline");
  const { data: comparison, isLoading, isError, refetch } = useComparison(params.runId, baseline);

  if (!baseline) {
    return <ErrorState message="This comparison view requires a ?baseline= run id." />;
  }
  if (isLoading) return <LoadingSkeleton rows={6} />;
  if (isError || !comparison) {
    return <ErrorState message="Could not load this comparison." onRetry={() => refetch()} />;
  }

  const metrics = comparison.metrics ?? [];
  const slices = comparison.slices ?? [];

  const underpowered = [
    ...metrics.filter((m) => !m.sufficient_power).map((m) => ({ slice: undefined, metric: m })),
    ...slices.flatMap((s) =>
      (s.metrics ?? []).filter((m) => !m.sufficient_power).map((m) => ({ slice: s.slice, metric: m }))
    ),
  ];

  const chartRows = [
    ...metrics.map((m) => ({ label: m.metric, metric: m })),
    ...slices.flatMap((s) =>
      (s.metrics ?? []).map((m) => ({ label: `${s.slice} / ${m.metric}`, metric: m }))
    ),
  ];

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-1">
        <h1 className="text-lg font-medium text-foreground">Comparison</h1>
        <p className="flex items-center gap-2 text-sm text-foreground-muted">
          baseline <MonoId id={comparison.baseline_run_id} /> vs candidate{" "}
          <Link href={`/runs/${comparison.candidate_run_id}`} className="hover:text-foreground">
            <MonoId id={comparison.candidate_run_id} />
          </Link>
        </p>
        <p className="font-data text-xs text-foreground-subtle">
          n={comparison.paired_case_count} · seed={comparison.seed} · b={comparison.b} · α=
          {comparison.alpha} · correction={comparison.correction_method}
        </p>
      </div>

      {underpowered.length > 0 ? (
        <div className="flex flex-col gap-2">
          {underpowered.map(({ slice, metric }, i) => (
            <InsufficientEvidencePanel
              key={i}
              metric={metric.metric}
              slice={slice}
              power={metric.power}
              additionalCasesNeeded={metric.additional_cases_needed}
            />
          ))}
        </div>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle>Δ by metric (whiskers = 95% CI)</CardTitle>
        </CardHeader>
        <CardContent>
          <ComparisonChart rows={chartRows} />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Overall</CardTitle>
        </CardHeader>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Metric</TableHead>
              <TableHead>n</TableHead>
              <TableHead>Δ</TableHead>
              <TableHead>95% CI</TableHead>
              <TableHead>corrected p</TableHead>
              <TableHead>significance</TableHead>
              <TableHead>power</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {metrics.map((metric) => (
              <MetricRow key={metric.metric} label={metric.metric} metric={metric} />
            ))}
          </TableBody>
        </Table>
      </Card>

      {slices.map((slice) => (
        <Card key={slice.slice}>
          <CardHeader>
            <CardTitle>Slice: {slice.slice}</CardTitle>
          </CardHeader>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Metric</TableHead>
                <TableHead>n</TableHead>
                <TableHead>Δ</TableHead>
                <TableHead>95% CI</TableHead>
                <TableHead>corrected p</TableHead>
                <TableHead>significance</TableHead>
                <TableHead>power</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {(slice.metrics ?? []).map((metric) => (
                <MetricRow key={metric.metric} label={metric.metric} metric={metric} />
              ))}
            </TableBody>
          </Table>
        </Card>
      ))}
    </div>
  );
}
