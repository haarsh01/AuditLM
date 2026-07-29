"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { Badge } from "@/components/ui/badge";
import { Card, CardHeader, CardTitle } from "@/components/ui/card";
import { ErrorState, LoadingSkeleton } from "@/components/states";
import { usePolicies } from "@/lib/api/hooks";
import type {
  HardBlockRule,
  PowerRule,
  RegressionRule,
  RequirementRule,
} from "@/lib/types";

function RuleList<T>({ rules, render }: { rules: T[] | undefined; render: (rule: T) => React.ReactNode }) {
  if (!rules || rules.length === 0) {
    return <p className="px-4 py-3 text-sm text-foreground-muted">None configured.</p>;
  }
  return <ul className="divide-y divide-border">{rules.map((rule, i) => (
    <li key={i} className="px-4 py-3">{render(rule)}</li>
  ))}</ul>;
}

export default function PolicyDetailPage() {
  const params = useParams<{ id: string }>();
  // Only one policy fixture exists; list+find keeps the single seam (usePolicies) rather than
  // adding a second getPolicy(id) query hook for one record.
  const { data, isLoading, isError, refetch } = usePolicies();
  const policy = data?.find((p) => p.id === params.id);

  if (isLoading) return <LoadingSkeleton rows={6} />;
  if (isError || !policy) {
    return <ErrorState message="Could not load this policy." onRetry={() => refetch()} />;
  }

  const spec = policy.spec;

  return (
    <div className="flex flex-col gap-6">
      <div className="flex items-center gap-2 text-sm text-foreground-muted">
        <Link href="/policies" className="hover:text-foreground">
          Policies
        </Link>
        <span>/</span>
        <span className="text-foreground">{policy.name}</span>
      </div>

      <div className="flex flex-col gap-1">
        <h1 className="text-lg font-medium text-foreground">{policy.name}</h1>
        <p className="font-data text-xs text-foreground-subtle">
          v{policy.version} · confidence level {spec.confidenceLevel ?? 0.95} · minimum cases{" "}
          {spec.minimumCases ?? 0}
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Hard blocks</CardTitle>
        </CardHeader>
        <RuleList<HardBlockRule>
          rules={spec.hardBlocks}
          render={(rule) => (
            <div className="flex flex-col gap-1">
              <div className="flex items-center gap-2">
                <span className="font-data text-sm text-foreground">{rule.id}</span>
                <Badge variant="block">
                  {rule.metric} {rule.comparator} {rule.threshold}
                </Badge>
              </div>
              {rule.description ? (
                <p className="text-sm text-foreground-muted">{rule.description}</p>
              ) : null}
            </div>
          )}
        />
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Requirements</CardTitle>
        </CardHeader>
        <RuleList<RequirementRule>
          rules={spec.requirements}
          render={(rule) => (
            <div className="flex flex-col gap-1">
              <div className="flex items-center gap-2">
                <span className="font-data text-sm text-foreground">{rule.id}</span>
                <Badge variant="neutral">
                  {rule.metric} {rule.comparator} {rule.threshold}
                  {rule.use_lower_confidence_bound ? " (lower CI bound)" : ""}
                </Badge>
              </div>
              {rule.description ? (
                <p className="text-sm text-foreground-muted">{rule.description}</p>
              ) : null}
            </div>
          )}
        />
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Regressions</CardTitle>
        </CardHeader>
        <RuleList<RegressionRule>
          rules={spec.regressions}
          render={(rule) => (
            <div className="flex flex-col gap-1">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-data text-sm text-foreground">{rule.id}</span>
                <Badge variant={rule.severity === "block" ? "block" : "warn"}>
                  {rule.severity}
                </Badge>
                {rule.slice ? <Badge variant="neutral">slice: {rule.slice}</Badge> : null}
                <span className="font-data text-xs text-foreground-muted">
                  max drop {rule.max_allowed_drop} ({rule.direction})
                </span>
              </div>
              {rule.description ? (
                <p className="text-sm text-foreground-muted">{rule.description}</p>
              ) : null}
            </div>
          )}
        />
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Power requirements</CardTitle>
        </CardHeader>
        <RuleList<PowerRule>
          rules={spec.powerRequirements}
          render={(rule) => (
            <div className="flex flex-col gap-1">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-data text-sm text-foreground">{rule.id}</span>
                {rule.slice ? <Badge variant="neutral">slice: {rule.slice}</Badge> : null}
                <span className="font-data text-xs text-foreground-muted">
                  min power {rule.min_power}
                  {rule.max_mde != null ? ` · max MDE ${rule.max_mde}` : ""}
                </span>
              </div>
              {rule.description ? (
                <p className="text-sm text-foreground-muted">{rule.description}</p>
              ) : null}
            </div>
          )}
        />
      </Card>
    </div>
  );
}
