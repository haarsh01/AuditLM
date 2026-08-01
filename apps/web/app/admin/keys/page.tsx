"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { useState } from "react";
import { DataTable } from "@/components/data-table";
import { EmptyState, ErrorState, LoadingSkeleton } from "@/components/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { useApiKeys, useCreateApiKey, useRevokeApiKey } from "@/lib/api/hooks";
import type { ApiKeySummary, Role } from "@/lib/api/types";
import { formatDateTime } from "@/lib/format";

const ROLES: Role[] = ["viewer", "operator", "admin"];

const ROLE_BADGE_VARIANT: Record<Role, "neutral" | "accent" | "warn"> = {
  viewer: "neutral",
  operator: "accent",
  admin: "warn",
};

/** Admin-only key management (ADR 0014 §4e). Reuses the runs-screen table/form pattern — no new
 * screen chrome. Gated by `AppNav` (only linked for admin) and by the API itself (403 for anyone
 * else); this page renders its own error state if reached without the admin permission. */
export default function AdminKeysPage() {
  const { data, isLoading, isError, refetch } = useApiKeys();
  const createKey = useCreateApiKey();
  const revokeKey = useRevokeApiKey();
  const [name, setName] = useState("");
  const [role, setRole] = useState<Role>("viewer");
  const [justIssued, setJustIssued] = useState<{ name: string; apiKey: string } | null>(null);

  const columns: ColumnDef<ApiKeySummary, unknown>[] = [
    {
      accessorKey: "name",
      header: "Name",
      cell: ({ row }) => <span className="text-foreground">{row.original.name}</span>,
    },
    {
      accessorKey: "role",
      header: "Role",
      cell: ({ row }) => (
        <Badge variant={ROLE_BADGE_VARIANT[row.original.role]}>{row.original.role}</Badge>
      ),
    },
    {
      accessorKey: "keyPrefix",
      header: "Prefix",
      cell: ({ row }) => <span className="font-data text-xs">{row.original.keyPrefix}…</span>,
    },
    {
      accessorKey: "createdAt",
      header: "Created",
      cell: ({ row }) => (
        <span className="text-foreground-muted">{formatDateTime(row.original.createdAt)}</span>
      ),
    },
    {
      id: "status",
      header: "Status",
      cell: ({ row }) =>
        row.original.revokedAt ? (
          <Badge variant="block">revoked</Badge>
        ) : (
          <Badge variant="pass">active</Badge>
        ),
    },
    {
      id: "actions",
      header: "",
      cell: ({ row }) =>
        row.original.revokedAt ? null : (
          <Button
            type="button"
            size="sm"
            variant="outline"
            disabled={revokeKey.isPending}
            onClick={() => revokeKey.mutate(row.original.id)}
          >
            Revoke
          </Button>
        ),
    },
  ];

  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-lg font-medium text-foreground">API keys</h1>

      <Card>
        <CardContent className="flex flex-col gap-3">
          <form
            className="flex flex-wrap items-center gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              const trimmed = name.trim();
              if (!trimmed) return;
              createKey.mutate(
                { name: trimmed, role },
                {
                  onSuccess: (created) => {
                    setJustIssued({ name: created.name, apiKey: created.apiKey });
                    setName("");
                  },
                }
              );
            }}
          >
            <Input
              placeholder="Principal name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              aria-label="New key's principal name"
              className="w-48"
              required
            />
            <Select value={role} onValueChange={(v) => setRole(v as Role)}>
              <SelectTrigger aria-label="New key's role" className="w-32">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {ROLES.map((r) => (
                  <SelectItem key={r} value={r}>
                    {r}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Button type="submit" size="sm" disabled={createKey.isPending || !name.trim()}>
              {createKey.isPending ? "Issuing…" : "Issue key"}
            </Button>
          </form>

          {justIssued ? (
            <div className="flex flex-col gap-1 rounded-md border border-warn/30 bg-warn-muted p-3">
              <p className="text-xs font-medium text-foreground">
                Key issued for {justIssued.name} — shown once, save it now:
              </p>
              <div className="flex items-center gap-2">
                <code className="font-data flex-1 overflow-x-auto rounded bg-surface-sunken px-2 py-1 text-xs text-foreground">
                  {justIssued.apiKey}
                </code>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => navigator.clipboard?.writeText(justIssued.apiKey)}
                >
                  Copy
                </Button>
                <Button type="button" size="sm" variant="ghost" onClick={() => setJustIssued(null)}>
                  Dismiss
                </Button>
              </div>
            </div>
          ) : null}
        </CardContent>
      </Card>

      {isLoading ? (
        <LoadingSkeleton rows={4} />
      ) : isError ? (
        <ErrorState message="Could not load API keys." onRetry={() => refetch()} />
      ) : data && data.length === 0 ? (
        <EmptyState title="No API keys yet" description="Issue the first one above." />
      ) : (
        <DataTable columns={columns} data={data ?? []} getRowId={(row) => row.id} />
      )}
    </div>
  );
}
