"use client";

import { useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { useSubmitAnnotation } from "@/lib/api/hooks";
import { useAuth } from "@/lib/auth-context";
import { formatDateTime } from "@/lib/format";
import type { HumanAnnotation } from "@/lib/types";

export function ReviewRow({ annotation }: { annotation: HumanAnnotation }) {
  const [reviewer, setReviewer] = useState("");
  const [label, setLabel] = useState<"pass" | "fail">("pass");
  const { mutate, isPending } = useSubmitAnnotation();
  const { hasRole } = useAuth();
  const resolved = annotation.label !== "pending_review";

  const perCriterion = (annotation.metadata as { per_criterion?: Array<{ id: string; score: number }> })
    .per_criterion;

  return (
    <Card>
      <CardContent className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="font-data text-sm text-foreground">{annotation.subject_id}</span>
          {resolved ? (
            <Badge variant={annotation.label === "pass" ? "pass" : "block"}>
              resolved: {annotation.label} by {annotation.reviewer}
            </Badge>
          ) : (
            <Badge variant="warn">pending review</Badge>
          )}
        </div>
        <p className="text-xs text-foreground-subtle">
          submitted {formatDateTime(annotation.created_at)} · rubric v{annotation.rubric_version}
        </p>
        {perCriterion ? (
          <div className="flex flex-wrap gap-2">
            {perCriterion.map((c) => (
              <span
                key={c.id}
                className="rounded-sm bg-surface-sunken px-2 py-1 font-data text-xs text-foreground-muted"
              >
                {c.id}: {c.score.toFixed(2)}
              </span>
            ))}
          </div>
        ) : null}

        {!resolved && hasRole("operator") ? (
          <form
            className="flex flex-wrap items-center gap-2 border-t border-border pt-3"
            onSubmit={(e) => {
              e.preventDefault();
              if (!reviewer.trim()) return;
              mutate({ caseId: annotation.subject_id, label, reviewer: reviewer.trim() });
            }}
          >
            <Input
              placeholder="Your name"
              value={reviewer}
              onChange={(e) => setReviewer(e.target.value)}
              aria-label={`Reviewer name for ${annotation.subject_id}`}
              className="w-40"
              required
            />
            <div className="flex overflow-hidden rounded-md border border-border">
              <button
                type="button"
                onClick={() => setLabel("pass")}
                aria-pressed={label === "pass"}
                className={`px-2.5 py-1.5 text-sm ${label === "pass" ? "bg-pass-muted text-pass" : "text-foreground-muted"}`}
              >
                Pass
              </button>
              <button
                type="button"
                onClick={() => setLabel("fail")}
                aria-pressed={label === "fail"}
                className={`px-2.5 py-1.5 text-sm ${label === "fail" ? "bg-block-muted text-block" : "text-foreground-muted"}`}
              >
                Fail
              </button>
            </div>
            <Button type="submit" size="sm" disabled={isPending || !reviewer.trim()}>
              {isPending ? "Submitting…" : "Submit review"}
            </Button>
          </form>
        ) : null}
      </CardContent>
    </Card>
  );
}
