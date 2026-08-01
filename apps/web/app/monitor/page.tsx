"use client";

import { AlertTriangle } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import { EmptyState, ErrorState, LoadingSkeleton } from "@/components/states";
import { HealthStatusBadge } from "@/components/health-status-badge";
import { MonoId } from "@/components/mono-id";
import { RuleOutcomeList } from "@/components/rule-outcome-list";
import { useDriftReports, useHealthSignals } from "@/lib/api/hooks";
import type { DriftReport, HealthSignal } from "@/lib/api/types";

function HealthSignalCard({ signal }: { signal: HealthSignal }) {
  return (
    <Card data-testid={`health-signal-${signal.status}`}>
      <CardContent className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <HealthStatusBadge status={signal.status} />
            <span className="font-data text-xs text-foreground-subtle">{signal.project_id}</span>
          </div>
          <span className="font-data text-xs text-foreground-subtle">
            window {new Date(signal.window_start).toLocaleDateString()} –{" "}
            {new Date(signal.window_end).toLocaleDateString()}
          </span>
        </div>
        {signal.reasons.length > 0 ? (
          <ul className="flex flex-col gap-1">
            {signal.reasons.map((reason, i) => (
              <li key={i} className="flex items-start gap-2 text-sm text-foreground-muted">
                <AlertTriangle className="mt-0.5 size-3.5 shrink-0 text-foreground-subtle" aria-hidden />
                {reason}
              </li>
            ))}
          </ul>
        ) : null}
        <details className="text-sm">
          <summary className="cursor-pointer text-foreground-muted hover:text-foreground">
            {signal.rule_outcomes.length} rule outcome{signal.rule_outcomes.length === 1 ? "" : "s"}
          </summary>
          <div className="mt-2 rounded-md border border-border">
            <RuleOutcomeList outcomes={signal.rule_outcomes} />
          </div>
        </details>
        <div className="flex items-center gap-3 font-data text-xs text-foreground-subtle">
          <span>
            signal <MonoId id={signal.id} />
          </span>
          {signal.drift_report_id ? (
            <span>
              drift report <MonoId id={signal.drift_report_id} />
            </span>
          ) : (
            <span>no baseline window — first cycle</span>
          )}
        </div>
      </CardContent>
    </Card>
  );
}

function DriftReportCard({ report }: { report: DriftReport }) {
  return (
    <Card>
      <CardContent className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="font-data text-sm text-foreground">{report.project_id}</span>
          <span className="font-data text-xs text-foreground-subtle">
            <MonoId id={report.id} />
          </span>
        </div>
        <div className="grid gap-2 sm:grid-cols-2">
          <div className="flex flex-col gap-0.5">
            <span className="text-xs text-foreground-subtle">Failure rate</span>
            <span className="font-data text-sm text-foreground">
              {(report.baseline_failure_rate * 100).toFixed(1)}% →{" "}
              {(report.current_failure_rate * 100).toFixed(1)}%
              <span
                className={
                  report.failure_rate_delta > 0 ? "ml-1 text-block" : "ml-1 text-foreground-subtle"
                }
              >
                ({report.failure_rate_delta >= 0 ? "+" : ""}
                {(report.failure_rate_delta * 100).toFixed(1)}pp)
              </span>
            </span>
          </div>
          <div className="flex flex-col gap-0.5">
            <span className="text-xs text-foreground-subtle">Injection/exploit rate</span>
            <span className="font-data text-sm text-foreground">
              {(report.baseline_injection_rate * 100).toFixed(1)}% →{" "}
              {(report.current_injection_rate * 100).toFixed(1)}%
            </span>
          </div>
        </div>
        <div className="overflow-x-auto rounded-md border border-border">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-border text-left text-xs text-foreground-subtle">
                <th className="px-3 py-2 font-medium">Metric</th>
                <th className="px-3 py-2 font-medium">Baseline mean</th>
                <th className="px-3 py-2 font-medium">Current mean</th>
                <th className="px-3 py-2 font-medium">PSI</th>
                <th className="px-3 py-2 font-medium">KS p-value</th>
                <th className="px-3 py-2 font-medium">Drifted</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {report.metrics.map((metric) => (
                <tr key={metric.metric}>
                  <td className="px-3 py-2 font-data text-foreground">{metric.metric}</td>
                  <td className="px-3 py-2 font-data text-foreground-muted">
                    {metric.baseline_mean.toFixed(3)}
                  </td>
                  <td className="px-3 py-2 font-data text-foreground-muted">
                    {metric.current_mean.toFixed(3)}
                  </td>
                  <td className="px-3 py-2 font-data text-foreground-muted">
                    {metric.psi.toFixed(3)}
                  </td>
                  <td className="px-3 py-2 font-data text-foreground-muted">
                    {metric.ks_p_value.toFixed(4)}
                  </td>
                  <td className="px-3 py-2">
                    <Badge variant={metric.drifted ? "block" : "neutral"}>
                      {metric.drifted ? "drifted" : "stable"}
                    </Badge>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </CardContent>
    </Card>
  );
}

export default function MonitorPage() {
  const health = useHealthSignals();
  const drift = useDriftReports();

  return (
    <div className="flex flex-col gap-8">
      <div>
        <h1 className="text-lg font-medium text-foreground">Production health</h1>
        <p className="text-sm text-foreground-muted">
          Continuous health/rollback signals from sampled production traffic (ADR 0016) — a
          signal only; AuditLM never executes a rollback or deploy.
        </p>
      </div>

      <section className="flex flex-col gap-3">
        <h2 className="text-sm font-medium text-foreground-muted">Health signals</h2>
        {health.isLoading ? (
          <LoadingSkeleton rows={2} />
        ) : health.isError ? (
          <ErrorState message="Could not load health signals." onRetry={() => health.refetch()} />
        ) : health.data && health.data.length === 0 ? (
          <EmptyState
            title="No health signals yet"
            description="The scheduled monitor cycle produces one after its first window with enough sampled traffic."
          />
        ) : (
          <div className="flex flex-col gap-3">
            {health.data?.map((signal) => (
              <HealthSignalCard key={signal.id} signal={signal} />
            ))}
          </div>
        )}
      </section>

      <section className="flex flex-col gap-3">
        <h2 className="text-sm font-medium text-foreground-muted">Drift reports</h2>
        {drift.isLoading ? (
          <LoadingSkeleton rows={2} />
        ) : drift.isError ? (
          <ErrorState message="Could not load drift reports." onRetry={() => drift.refetch()} />
        ) : drift.data && drift.data.length === 0 ? (
          <EmptyState
            title="No drift reports yet"
            description="A drift report appears once a second monitor-cycle window can be compared against a prior one."
          />
        ) : (
          <div className="flex flex-col gap-3">
            {drift.data?.map((report) => (
              <DriftReportCard key={report.id} report={report} />
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
