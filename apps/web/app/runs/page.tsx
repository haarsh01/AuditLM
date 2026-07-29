"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { DataTable } from "@/components/data-table";
import { LoadingSkeleton, ErrorState } from "@/components/states";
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
import { useRuns } from "@/lib/api/hooks";
import type { RunSummary } from "@/lib/api/types";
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
  const [search, setSearch] = useState("");
  const [verdictFilter, setVerdictFilter] = useState<(typeof VERDICT_FILTERS)[number]>("all");
  const router = useRouter();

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
      <div className="flex items-center justify-between">
        <h1 className="text-lg font-medium text-foreground">Runs</h1>
      </div>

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
