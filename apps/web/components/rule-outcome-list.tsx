import { Check, MinusCircle, X } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import type { RuleOutcome } from "@/lib/types";

// A plain Record keyed by the generated `Family` union would silently omit any family value the
// backend has added since the frontend types were last regenerated (true today for Phase 7's
// "redteam" and Phase 8's "health_drift" — see PROJECT_STATE.md) — read as a general lookup with a
// readable fallback instead, so a new family renders its own name rather than going blank.
const FAMILY_LABEL: Partial<Record<string, string>> = {
  guard: "guard",
  hard_block: "hard block",
  requirement: "requirement",
  regression: "regression",
  power: "power",
  redteam: "red team",
  health_drift: "health/drift",
};

function RuleRow({ outcome }: { outcome: RuleOutcome }) {
  const applicable = outcome.applicable ?? true;
  return (
    <li className="flex items-start gap-3 px-4 py-2.5">
      <span className="mt-0.5">
        {!applicable ? (
          <MinusCircle className="size-4 text-foreground-subtle" aria-label="not applicable" />
        ) : outcome.passed ? (
          <Check className="size-4 text-pass" aria-label="passed" />
        ) : (
          <X className="size-4 text-block" aria-label="failed" />
        )}
      </span>
      <div className="flex min-w-0 flex-1 flex-col gap-0.5">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-data text-sm text-foreground">{outcome.rule}</span>
          <Badge variant="neutral">{FAMILY_LABEL[outcome.family] ?? outcome.family}</Badge>
          {!applicable ? <Badge variant="neutral">n/a</Badge> : null}
        </div>
        {outcome.reason ? (
          <p className="text-sm text-foreground-muted">{outcome.reason}</p>
        ) : null}
        {(outcome.evidence_refs?.length ?? 0) > 0 ? (
          <p className="font-data text-xs text-foreground-subtle">
            {outcome.evidence_refs?.length} evidence reference
            {outcome.evidence_refs?.length === 1 ? "" : "s"}
          </p>
        ) : null}
      </div>
    </li>
  );
}

export function RuleOutcomeList({ outcomes }: { outcomes: RuleOutcome[] }) {
  if (outcomes.length === 0) {
    return <p className="px-4 py-6 text-sm text-foreground-muted">No policy rules evaluated.</p>;
  }
  return (
    <ul className={cn("divide-y divide-border")}>
      {outcomes.map((outcome, i) => (
        <RuleRow key={`${outcome.rule}-${i}`} outcome={outcome} />
      ))}
    </ul>
  );
}
