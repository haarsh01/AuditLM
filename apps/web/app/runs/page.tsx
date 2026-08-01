"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { DataTable } from "@/components/data-table";
import { LoadingSkeleton, ErrorState } from "@/components/states";
import { StatusBadge } from "@/components/status-badge";
import { TriggerRunForm } from "@/components/trigger-run-form";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Input } from "@/components/ui/input";
import { VerdictBadge } from "@/components/verdict-badge";
import { MonoId } from "@/components/mono-id";
import { useRunRequests, useRuns } from "@/lib/api/hooks";
import type { RunSummary } from "@/lib/api/types";
import { useAuth } from "@/lib/auth-context";
import { formatDateTime } from "@/lib/format";
import type { Decision } from "@/lib/types";

const VERDICT_FILTERS: Array<Decision | "all"> = [
  "all",
  "PASS",
  "WARN",
  "BLOCK",
  "INSUFFICIENT_EVIDENCE",
];

const columns: ColumnDef<RunSummary, unknown>[] = [
  {
    accessorKey: "id",
    header: "Run",
    cell: ({ row }) => <MonoId id={row.original.id} />,
  },
  {
    accessorKey: "suiteId",
    header: "Suite",
    cell: ({ row }) => <span className="text-foreground">{row.original.suiteId}</span>,
  },
  {
    accessorKey: "decision",
    header: "Verdict",
    cell: ({ row }) => <VerdictBadge decision={row.original.decision} />,
  },
  {
    id: "cases",
    header: "Cases",
    cell: ({ row }) => (
      <span className="font-data text-xs text-foreground-muted">
        {row.original.passCount}/{row.original.caseCount} passed
        {row.original.abstainedCount > 0 ? ` · ${row.original.abstainedCount} abstained` : ""}
      </span>
    ),
  },
  {
    id: "findings",
    header: "Critical findings",
    cell: ({ row }) =>
      row.original.criticalFindingCount > 0 ? (
        <span className="font-data text-sm text-block">{row.original.criticalFindingCount}</span>
      ) : (
        <span className="text-foreground-subtle">—</span>
      ),
  },
  {
    accessorKey: "startedAt",
    header: "Started",
    cell: ({ row }) => (
      <span className="text-foreground-muted">{formatDateTime(row.original.startedAt)}</span>
    ),
  },
];

export default function RunsPage() {
  const { data, isLoading, isError, refetch } = useRuns();
  const { data: runRequests } = useRunRequests();
  const [search, setSearch] = useState("");
  const [verdictFilter, setVerdictFilter] = useState<(typeof VERDICT_FILTERS)[number]>("all");
  const router = useRouter();
  const { hasRole } = useAuth();

  // Succeeded requests already appear as full rows in the table below via their runId — this
  // strip is for everything that doesn't have one yet, including a failed trigger's error.
  const inProgress = (runRequests ?? []).filter((r) => r.status !== "succeeded");

  const filtered = useMemo(() => {
    if (!data) return [];
    return data.filter((run) => {
      const matchesVerdict = verdictFilter === "all" || run.decision === verdictFilter;
      const matchesSearch =
        search.trim() === "" ||
        run.id.toLowerCase().includes(search.toLowerCase()) ||
        run.suiteId.toLowerCase().includes(search.toLowerCase());
      return matchesVerdict && matchesSearch;
    });
  }, [data, search, verdictFilter]);

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-lg font-medium text-foreground">Runs</h1>
        {hasRole("operator") ? <TriggerRunForm /> : null}
      </div>

      {inProgress.length > 0 ? (
        <div className="flex flex-col gap-2 rounded-lg border border-border bg-surface-raised p-3">
          <span className="text-xs font-medium text-foreground-muted">Triggered runs</span>
          {inProgress.map((r) => (
            <div key={r.requestId} className="flex flex-wrap items-center gap-3 text-sm">
              <StatusBadge status={r.status} />
              <span className="font-data text-xs text-foreground-muted">{r.suiteKey}</span>
              <span className="font-data text-xs text-foreground-subtle">{r.requestId}</span>
              {r.error ? <span className="text-xs text-block">{r.error}</span> : null}
            </div>
          ))}
        </div>
      ) : null}

      <div className="flex flex-wrap items-center gap-2">
        <Input
          placeholder="Search by run id or suite…"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          className="w-64"
          aria-label="Search runs"
        />
        <Select
          value={verdictFilter}
          onValueChange={(v) => setVerdictFilter(v as (typeof VERDICT_FILTERS)[number])}
        >
          <SelectTrigger aria-label="Filter by verdict" className="w-48">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {VERDICT_FILTERS.map((v) => (
              <SelectItem key={v} value={v}>
                {v === "all" ? "All verdicts" : v}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>

      {isLoading ? (
        <LoadingSkeleton rows={6} />
      ) : isError ? (
        <ErrorState message="Could not load runs." onRetry={() => refetch()} />
      ) : (
        <DataTable
          columns={columns}
          data={filtered}
          getRowId={(row) => row.id}
          onRowClick={(row) => router.push(`/runs/${row.id}`)}
          emptyTitle="No runs match your filters"
          emptyDescription="Try clearing the search or verdict filter."
        />
      )}
    </div>
  );
}
