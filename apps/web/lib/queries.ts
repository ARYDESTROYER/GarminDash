"use client";

/**
 * TanStack Query v5 hooks. staleTime is inherited from the QueryClient
 * defaults (60_000, set in app/providers.tsx per BUILD_CONTRACT §9.1).
 */

import {
  useMutation,
  useQueries,
  useQuery,
  useQueryClient,
  type UseQueryResult,
} from "@tanstack/react-query";

import {
  getConsent,
  getEgress,
  getLabs,
  getModels,
  getReadiness,
  getSyncState,
  getTimeseries,
  getToday,
  isMock,
  putConsent,
  uploadLabReport,
  verifyLab,
  type LabsParams,
  type TimeseriesParams,
} from "@/lib/api";
import type {
  ConsentEntry,
  EgressResponse,
  LabsResponse,
  LabVerifyRequest,
  ModelsResponse,
  Readiness,
  SyncState,
  TimeseriesResponse,
  TodayResponse,
} from "@/lib/types";

/** Centralized query keys so pages and prefetch stay in sync. */
export const queryKeys = {
  today: ["today"] as const,
  readiness: ["readiness"] as const,
  timeseries: (p: TimeseriesParams) => ["timeseries", p] as const,
  labs: (p: LabsParams) => ["labs", p] as const,
  consent: ["consent"] as const,
  egress: ["egress"] as const,
  sync: ["sync"] as const,
  models: ["models"] as const,
};

export function useToday(): UseQueryResult<TodayResponse> {
  return useQuery({ queryKey: queryKeys.today, queryFn: getToday });
}

export function useReadiness(): UseQueryResult<Readiness> {
  return useQuery({ queryKey: queryKeys.readiness, queryFn: getReadiness });
}

export function useTimeseries(
  params: TimeseriesParams,
): UseQueryResult<TimeseriesResponse> {
  return useQuery({
    queryKey: queryKeys.timeseries(params),
    queryFn: () => getTimeseries(params),
    enabled: Boolean(params.loinc),
  });
}

export function useLabs(params: LabsParams = {}): UseQueryResult<LabsResponse> {
  return useQuery({
    queryKey: queryKeys.labs(params),
    queryFn: () => getLabs(params),
  });
}

export function useConsent(): UseQueryResult<ConsentEntry[]> {
  return useQuery({ queryKey: queryKeys.consent, queryFn: getConsent });
}

export function useEgress(): UseQueryResult<EgressResponse> {
  return useQuery({ queryKey: queryKeys.egress, queryFn: getEgress });
}

export function useSyncState(): UseQueryResult<SyncState> {
  return useQuery({ queryKey: queryKeys.sync, queryFn: getSyncState });
}

export function useModels(): UseQueryResult<ModelsResponse> {
  return useQuery({ queryKey: queryKeys.models, queryFn: getModels });
}

export function useVerifyLab() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (vars: { id: string; body: LabVerifyRequest }) =>
      verifyLab(vars.id, vars.body),
    onSuccess: (_data, vars) => {
      // Write the transition into every cached labs query so the row updates
      // immediately (in mock mode a refetch would return identical data).
      qc.setQueriesData<LabsResponse>({ queryKey: ["labs"] }, (old) =>
        old
          ? {
              results: old.results.map((r) =>
                r.id === vars.id
                  ? {
                      ...r,
                      verification_status: vars.body.status,
                      ...(vars.body.value != null
                        ? { value: vars.body.value }
                        : {}),
                      ...(vars.body.unit ? { unit: vars.body.unit } : {}),
                    }
                  : r,
              ),
            }
          : old,
      );
      // Real mode: reconcile with the server's canonical row afterwards.
      if (!isMock()) void qc.invalidateQueries({ queryKey: ["labs"] });
    },
  });
}

/** Upload one lab report; new rows appear in the table via invalidation. */
export function useUploadLabReport() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (file: File) => uploadLabReport(file),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["labs"] });
    },
  });
}

export function useUpdateConsent() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (entries: ConsentEntry[]) => putConsent(entries),
    onSuccess: (data) => {
      qc.setQueryData(queryKeys.consent, data);
    },
  });
}

/**
 * One hook call for a DYNAMIC list of timeseries queries (TanStack useQueries),
 * so callers can request N metrics without violating the rules of hooks.
 */
export function useTimeseriesList(
  paramsList: TimeseriesParams[],
): UseQueryResult<TimeseriesResponse>[] {
  return useQueries({
    queries: paramsList.map((params) => ({
      queryKey: queryKeys.timeseries(params),
      queryFn: () => getTimeseries(params),
      enabled: Boolean(params.loinc),
    })),
  }) as UseQueryResult<TimeseriesResponse>[];
}
