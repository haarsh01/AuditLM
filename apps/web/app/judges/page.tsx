"use client";

import { ShieldCheck, ShieldX } from "lucide-react";
import Link from "next/link";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import { ErrorState, LoadingSkeleton } from "@/components/states";
import { useCertificates } from "@/lib/api/hooks";

export default function JudgesPage() {
  const { data, isLoading, isError, refetch } = useCertificates();

  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-lg font-medium text-foreground">Judge reliability</h1>

      {isLoading ? (
        <LoadingSkeleton rows={2} />
      ) : isError ? (
        <ErrorState message="Could not load judge certificates." onRetry={() => refetch()} />
      ) : (
        <div className="grid gap-3 sm:grid-cols-2">
          {data?.map(({ id, certificate }) => (
            <Link key={id} href={`/judges/${id}`}>
              <Card className="transition-colors hover:border-border-strong">
                <CardContent className="flex flex-col gap-2">
                  <div className="flex items-center justify-between">
                    <span className="font-data text-sm text-foreground">
                      {certificate.judge_id}@{certificate.judge_version}
                    </span>
                    {certificate.is_trusted ? (
                      <Badge variant="pass">
                        <ShieldCheck className="size-3.5" /> trusted
                      </Badge>
                    ) : (
                      <Badge variant="block">
                        <ShieldX className="size-3.5" /> not trusted
                      </Badge>
                    )}
                  </div>
                  <p className="text-sm text-foreground-muted">
                    model: {certificate.model} · provider: {certificate.provider}
                  </p>
                  <p className="font-data text-xs text-foreground-subtle">
                    κ={certificate.cohens_kappa.toFixed(3)} (threshold{" "}
                    {certificate.kappa_threshold.toFixed(2)}) · gold set {certificate.gold_set_size}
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
