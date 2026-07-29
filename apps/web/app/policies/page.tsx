"use client";

import Link from "next/link";
import { Card, CardContent } from "@/components/ui/card";
import { ErrorState, LoadingSkeleton } from "@/components/states";
import { usePolicies } from "@/lib/api/hooks";

export default function PoliciesPage() {
  const { data, isLoading, isError, refetch } = usePolicies();

  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-lg font-medium text-foreground">Policies</h1>

      {isLoading ? (
        <LoadingSkeleton rows={2} />
      ) : isError ? (
        <ErrorState message="Could not load policies." onRetry={() => refetch()} />
      ) : (
        <div className="grid gap-3 sm:grid-cols-2">
          {data?.map((policy) => (
            <Link key={policy.id} href={`/policies/${policy.id}`}>
              <Card className="transition-colors hover:border-border-strong">
                <CardContent className="flex flex-col gap-1.5">
                  <span className="text-sm font-medium text-foreground">{policy.name}</span>
                  <span className="font-data text-xs text-foreground-subtle">
                    v{policy.version} · {policy.id}
                  </span>
                  <p className="text-xs text-foreground-muted">
                    {policy.spec.hardBlocks?.length ?? 0} hard blocks ·{" "}
                    {policy.spec.requirements?.length ?? 0} requirements ·{" "}
                    {policy.spec.regressions?.length ?? 0} regressions ·{" "}
                    {policy.spec.powerRequirements?.length ?? 0} power requirements
                  </p>
                </CardContent>
              </Card>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
