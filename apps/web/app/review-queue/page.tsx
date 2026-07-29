"use client";

import { EmptyState, ErrorState, LoadingSkeleton } from "@/components/states";
import { ReviewRow } from "@/components/review-row";
import { useReviewQueue } from "@/lib/api/hooks";

export default function ReviewQueuePage() {
  const { data, isLoading, isError, refetch } = useReviewQueue();

  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center justify-between">
        <h1 className="text-lg font-medium text-foreground">Human review queue</h1>
        {data ? (
          <span className="font-data text-xs text-foreground-subtle">
            {data.filter((a) => a.label === "pending_review").length} pending · {data.length} total
          </span>
        ) : null}
      </div>

      {isLoading ? (
        <LoadingSkeleton rows={4} />
      ) : isError ? (
        <ErrorState message="Could not load the review queue." onRetry={() => refetch()} />
      ) : data && data.length === 0 ? (
        <EmptyState
          title="Nothing pending review"
          description="Cases route here when a judge abstains — nothing has abstained yet."
        />
      ) : (
        <div className="flex flex-col gap-3">
          {data?.map((annotation) => (
            <ReviewRow key={annotation.id} annotation={annotation} />
          ))}
        </div>
      )}
    </div>
  );
}
