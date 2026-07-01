/**
 * Typed fetchers for every backend endpoint (BUILD_CONTRACT.md §API shapes).
 *
 * When NEXT_PUBLIC_API_MOCK !== '0' (the default) these resolve against the
 * bundled deterministic mock dataset, so the app renders fully without a
 * backend (next build + Playwright). Set NEXT_PUBLIC_API_MOCK=0 to hit the real
 * FastAPI at NEXT_PUBLIC_API_BASE.
 */

import {
  buildConsent,
  buildEgress,
  buildLabs,
  buildReadiness,
  buildSyncState,
  buildTimeseries,
  buildToday,
  MODEL_ALIASES,
} from "@/lib/mock/dataset";
import type {
  Aggregation,
  ConsentEntry,
  EgressResponse,
  LabsResponse,
  LabVerifyRequest,
  ModelAlias,
  Readiness,
  SyncState,
  TimeseriesResponse,
  TodayResponse,
} from "@/lib/types";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";

/** Mock mode is ON unless explicitly disabled with '0'. */
export function isMock(): boolean {
  return process.env.NEXT_PUBLIC_API_MOCK !== "0";
}

async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: { "content-type": "application/json", ...init?.headers },
  });
  if (!res.ok) {
    throw new Error(`API ${path} failed: ${res.status} ${res.statusText}`);
  }
  return (await res.json()) as T;
}

export interface TimeseriesParams {
  loinc: string;
  start?: string;
  end?: string;
  agg?: Aggregation;
}

export async function getTimeseries(
  params: TimeseriesParams,
): Promise<TimeseriesResponse> {
  if (isMock()) return buildTimeseries(params.loinc);
  const qs = new URLSearchParams({ loinc: params.loinc });
  if (params.start) qs.set("start", params.start);
  if (params.end) qs.set("end", params.end);
  if (params.agg) qs.set("agg", params.agg);
  return fetchJson<TimeseriesResponse>(`/api/metrics/timeseries?${qs}`);
}

export async function getToday(): Promise<TodayResponse> {
  if (isMock()) return buildToday();
  return fetchJson<TodayResponse>("/api/metrics/today");
}

export async function getReadiness(): Promise<Readiness> {
  if (isMock()) return buildReadiness();
  const today = await getToday();
  return today.readiness;
}

export interface LabsParams {
  panel?: string;
  status?: string;
}

export async function getLabs(params: LabsParams = {}): Promise<LabsResponse> {
  if (isMock()) {
    let results = buildLabs();
    if (params.panel) results = results.filter((r) => r.panel === params.panel);
    if (params.status) {
      results = results.filter((r) => r.verification_status === params.status);
    }
    return { results };
  }
  const qs = new URLSearchParams();
  if (params.panel) qs.set("panel", params.panel);
  if (params.status) qs.set("status", params.status);
  const suffix = qs.toString() ? `?${qs}` : "";
  return fetchJson<LabsResponse>(`/api/labs${suffix}`);
}

export async function verifyLab(
  id: string,
  body: LabVerifyRequest,
): Promise<{ ok: boolean }> {
  if (isMock()) return { ok: true };
  return fetchJson<{ ok: boolean }>(`/api/labs/${id}/verify`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function getConsent(): Promise<ConsentEntry[]> {
  if (isMock()) return buildConsent();
  return fetchJson<ConsentEntry[]>("/api/settings/consent");
}

export async function putConsent(
  entries: ConsentEntry[],
): Promise<ConsentEntry[]> {
  if (isMock()) return entries;
  return fetchJson<ConsentEntry[]>("/api/settings/consent", {
    method: "PUT",
    body: JSON.stringify(entries),
  });
}

export async function getEgress(): Promise<EgressResponse> {
  if (isMock()) return { events: buildEgress() };
  return fetchJson<EgressResponse>("/api/settings/egress");
}

export async function getSyncState(): Promise<SyncState> {
  if (isMock()) return buildSyncState();
  return fetchJson<SyncState>("/api/sync/state");
}

export async function getModels(): Promise<ModelAlias[]> {
  if (isMock()) return MODEL_ALIASES;
  return fetchJson<ModelAlias[]>("/api/chat/models");
}
