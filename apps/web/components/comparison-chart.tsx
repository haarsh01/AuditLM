"use client";

import {
  Bar,
  BarChart,
  Cell,
  ErrorBar,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { MetricComparison } from "@/lib/types";

interface ChartRow {
  label: string;
  delta: number;
  ciOffset: [number, number];
  significant: boolean;
  sufficientPower: boolean;
}

function toRows(rows: Array<{ label: string; metric: MetricComparison }>): ChartRow[] {
  return rows.map(({ label, metric }) => ({
    label,
    delta: metric.delta,
    ciOffset: [metric.delta - metric.ci_low, metric.ci_high - metric.delta],
    significant: metric.statistically_significant,
    sufficientPower: metric.sufficient_power,
  }));
}

function barColor(row: ChartRow): string {
  if (!row.sufficientPower) return "var(--color-warn)";
  if (row.significant && row.delta < 0) return "var(--color-block)";
  if (row.significant) return "var(--color-pass)";
  return "var(--color-foreground-subtle)";
}

export function ComparisonChart({ rows }: { rows: Array<{ label: string; metric: MetricComparison }> }) {
  const data = toRows(rows);
  const height = Math.max(80, data.length * 44 + 24);

  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={data} layout="vertical" margin={{ top: 8, right: 24, bottom: 8, left: 8 }}>
        <XAxis
          type="number"
          tick={{ fontSize: 11, fill: "var(--color-foreground-subtle)" }}
          tickFormatter={(v: number) => v.toFixed(2)}
          stroke="var(--color-border)"
        />
        <YAxis
          type="category"
          dataKey="label"
          width={140}
          tick={{ fontSize: 12, fill: "var(--color-foreground-muted)" }}
          stroke="var(--color-border)"
        />
        <ReferenceLine x={0} stroke="var(--color-border-strong)" />
        <Tooltip
          contentStyle={{
            background: "var(--color-surface-raised)",
            border: "1px solid var(--color-border)",
            borderRadius: 6,
            fontSize: 12,
          }}
          formatter={(value) => (typeof value === "number" ? value.toFixed(4) : String(value))}
        />
        <Bar dataKey="delta" barSize={14} radius={2} isAnimationActive={false}>
          {data.map((row) => (
            <Cell key={row.label} fill={barColor(row)} />
          ))}
          <ErrorBar
            dataKey="ciOffset"
            direction="x"
            width={4}
            strokeWidth={1.5}
            stroke="var(--color-foreground-subtle)"
            isAnimationActive={false}
          />
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}
