"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api/client";
import type { ApiKeyCreateInput, TriggerRunInput } from "@/lib/api/types";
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
  runRequests: ["run-requests"] as const,
  me: (apiKey: string | null) => ["me", apiKey] as const,
  apiKeys: ["admin", "keys"] as const,
  healthSignals: ["health-signals"] as const,
  driftReports: ["drift-reports"] as const,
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

/** ADR 0013 — polls while any request is in flight so the "in progress" list on the runs screen
 * stays live without a manual refresh; harmless (just a network no-op) once everything settles. */
export function useRunRequests() {
  return useQuery({
    queryKey: queryKeys.runRequests,
    queryFn: api.getRunRequests,
    refetchInterval: 2000,
  });
}

export function useTriggerRun() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: TriggerRunInput) => api.triggerRun(input),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.runRequests });
      queryClient.invalidateQueries({ queryKey: queryKeys.runs });
    },
  });
}

/** ADR 0014 — `apiKey` is part of the query key so signing in/out (a different stored key)
 * always refetches rather than serving a stale principal from cache. */
export function useMe(apiKey: string | null) {
  return useQuery({
    queryKey: queryKeys.me(apiKey),
    queryFn: api.getMe,
    retry: false,
  });
}

export function useApiKeys() {
  return useQuery({ queryKey: queryKeys.apiKeys, queryFn: api.getApiKeys });
}

export function useCreateApiKey() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: ApiKeyCreateInput) => api.createApiKey(input),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.apiKeys }),
  });
}

export function useRevokeApiKey() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.revokeApiKey(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.apiKeys }),
  });
}

/** ADR 0016 — the production feedback loop's health/drift read surface. */
export function useHealthSignals() {
  return useQuery({ queryKey: queryKeys.healthSignals, queryFn: api.getHealthSignals });
}

export function useDriftReports() {
  return useQuery({ queryKey: queryKeys.driftReports, queryFn: api.getDriftReports });
}
