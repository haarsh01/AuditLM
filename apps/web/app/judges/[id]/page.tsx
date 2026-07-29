"use client";

import { ShieldCheck, ShieldX } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ErrorState, LoadingSkeleton } from "@/components/states";
import { MetricCard } from "@/components/metric-card";
import { useCertificate } from "@/lib/api/hooks";
import type { BiasScanDetail } from "@/lib/api/types";
import { formatDateTime } from "@/lib/format";

export default function CertificateDetailPage() {
  const params = useParams<{ id: string }>();
  const { data, isLoading, isError, refetch } = useCertificate(params.id);

  if (isLoading) return <LoadingSkeleton rows={6} />;
  if (isError || !data) {
    return <ErrorState message="Could not load this certificate." onRetry={() => refetch()} />;
  }

  const { certificate } = data;
  const bias = certificate.bias_scan as BiasScanDetail;

  return (
    <div className="flex flex-col gap-6">
      <div className="flex items-center gap-2 text-sm text-foreground-muted">
        <Link href="/judges" className="hover:text-foreground">
          Judges
        </Link>
        <span>/</span>
        <span className="font-data text-foreground">{data.id}</span>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-col gap-1">
          <div className="flex items-center gap-2">
            <span className="text-lg font-medium text-foreground">
              {certificate.judge_id}@{certificate.judge_version}
            </span>
            {certificate.is_trusted ? (
              <Badge variant="pass">
                <ShieldCheck className="size-3.5" /> trusted to gate
              </Badge>
            ) : (
              <Badge variant="block">
                <ShieldX className="size-3.5" /> not trusted to gate
              </Badge>
            )}
          </div>
          <p className="text-sm text-foreground-muted">
            provider: {certificate.provider} · model: {certificate.model} · rubric{" "}
            {certificate.rubric_id}@{certificate.rubric_version}
          </p>
          <p className="text-xs text-foreground-subtle">
            generated {formatDateTime(certificate.generated_at)}
          </p>
        </div>
      </div>

      {!certificate.is_trusted ? (
        <div className="rounded-lg border border-block/30 bg-block-muted p-3 text-sm text-foreground">
          This judge cannot resolve a run to PASS on its own — the policy gate&apos;s
          no_untrusted_judge_results guard downgrades any such run to at best WARN.
        </div>
      ) : null}

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <MetricCard
          label="Cohen's kappa"
          value={certificate.cohens_kappa.toFixed(3)}
          status={certificate.cohens_kappa >= certificate.kappa_threshold ? "pass" : "block"}
          detail={`threshold ${certificate.kappa_threshold.toFixed(2)}`}
        />
        <MetricCard label="Raw agreement" value={`${(certificate.raw_agreement * 100).toFixed(0)}%`} />
        <MetricCard label="Gold set size" value={String(certificate.gold_set_size)} />
        {certificate.effective_independent_judges != null ? (
          <MetricCard
            label="Effective independent judges"
            value={certificate.effective_independent_judges.toFixed(2)}
          />
        ) : null}
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Bias scan</CardTitle>
        </CardHeader>
        <CardContent className="grid grid-cols-2 gap-4 sm:grid-cols-3">
          <div>
            <p className="text-xs text-foreground-subtle">Position-swap delta</p>
            <p className="font-data text-sm text-foreground">
              {bias.position_swap_delta?.toFixed(4) ?? "—"}{" "}
              {bias.position_swap_flagged ? <Badge variant="warn">flagged</Badge> : null}
            </p>
          </div>
          <div>
            <p className="text-xs text-foreground-subtle">Verbosity correlation</p>
            <p className="font-data text-sm text-foreground">
              {bias.verbosity_correlation?.toFixed(4) ?? "—"}{" "}
              {bias.verbosity_flagged ? <Badge variant="warn">flagged</Badge> : null}
            </p>
          </div>
          <div>
            <p className="text-xs text-foreground-subtle">Self-preference</p>
            <p className="font-data text-sm text-foreground">
              {bias.self_preference_flag ? (
                <Badge variant="block">flagged</Badge>
              ) : (
                <Badge variant="pass">clear</Badge>
              )}
            </p>
          </div>
        </CardContent>
      </Card>

      {certificate.members ? (
        <Card>
          <CardHeader>
            <CardTitle>Panel members</CardTitle>
          </CardHeader>
          <CardContent>
            <pre className="max-h-72 overflow-auto font-data text-xs text-foreground-muted">
              {JSON.stringify(certificate.members, null, 2)}
            </pre>
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}
