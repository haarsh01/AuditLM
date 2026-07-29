"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api/client";
import type { HumanAnnotation } from "@/lib/types";

export const queryKeys = {
  runs: ["runs"] as const,
  run: (id: string) => ["runs", id] as const,
  caseEvidence: (runId: string, caseId: string) => ["runs", runId, "cases", caseId] as const,
  comparison: (runId: string, baselineId: string) =>
    ["runs", runId, "comparison", baselineId] as const,
  certificates: ["judges", "certificates"] as const,
  certificate: (id: string) => ["judges", "certificates", id] as const,
  reviewQueue: ["review-queue"] as const,
  policies: ["policies"] as const,
  policy: (id: string) => ["policies", id] as const,
};

export function useRuns() {
  return useQuery({ queryKey: queryKeys.runs, queryFn: api.getRuns });
}

export function useRun(id: string) {
  return useQuery({ queryKey: queryKeys.run(id), queryFn: () => api.getRun(id) });
}

export function useCaseEvidence(runId: string, caseId: string) {
  return useQuery({
    queryKey: queryKeys.caseEvidence(runId, caseId),
    queryFn: () => api.getCaseEvidence(runId, caseId),
  });
}

export function useComparison(runId: string, baselineId: string | null) {
  return useQuery({
    queryKey: queryKeys.comparison(runId, baselineId ?? ""),
    queryFn: () => api.getComparison(runId, baselineId as string),
    enabled: baselineId != null,
  });
}

export function useCertificates() {
  return useQuery({ queryKey: queryKeys.certificates, queryFn: api.getCertificates });
}

export function useCertificate(id: string) {
  return useQuery({ queryKey: queryKeys.certificate(id), queryFn: () => api.getCertificate(id) });
}

export function useReviewQueue() {
  return useQuery({ queryKey: queryKeys.reviewQueue, queryFn: api.getReviewQueue });
}

export function usePolicies() {
  return useQuery({ queryKey: queryKeys.policies, queryFn: api.getPolicies });
}

export function useSubmitAnnotation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      caseId,
      label,
      reviewer,
      confidence,
    }: {
      caseId: string;
      label: string;
      reviewer: string;
      confidence?: number;
    }) => api.submitAnnotation(caseId, { label, reviewer, confidence }),
    onMutate: async ({ caseId, label, reviewer }) => {
      await queryClient.cancelQueries({ queryKey: queryKeys.reviewQueue });
      const previous = queryClient.getQueryData<HumanAnnotation[]>(queryKeys.reviewQueue);
      queryClient.setQueryData<HumanAnnotation[]>(queryKeys.reviewQueue, (old) =>
        (old ?? []).map((entry) =>
          entry.subject_id === caseId ? { ...entry, label, reviewer } : entry
        )
      );
      return { previous };
    },
    onError: (_err, _vars, context) => {
      if (context?.previous) queryClient.setQueryData(queryKeys.reviewQueue, context.previous);
    },
    onSettled: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.reviewQueue });
    },
  });
}
