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
  buildLabUpload,
  buildReadiness,
  buildSyncState,
  buildTimeseries,
  buildToday,
  MODELS_RESPONSE,
} from "@/lib/mock/dataset";
import type {
  Aggregation,
  ConsentEntry,
  EgressResponse,
  LabsResponse,
  LabUploadResponse,
  LabVerifyRequest,
  ModelsResponse,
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

/** Non-2xx API response, carrying the FastAPI `detail` string when present. */
export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, detail: string) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
  }
}

/** Read FastAPI's `{ detail }` from an error response, tolerating non-JSON. */
async function errorDetail(res: Response): Promise<string> {
  try {
    const body = (await res.json()) as { detail?: unknown };
    if (typeof body.detail === "string" && body.detail) return body.detail;
  } catch {
    // fall through to the generic message
  }
  return `Request failed: ${res.status} ${res.statusText}`;
}

async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: { "content-type": "application/json", ...init?.headers },
  });
  if (!res.ok) {
    throw new ApiError(res.status, await errorDetail(res));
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

/** Client-side mirror of the backend's upload limits (25 MB, PDF/TXT only). */
export const MAX_UPLOAD_BYTES = 25 * 1024 * 1024;

const UPLOAD_EXTENSIONS = [".pdf", ".txt"];

function isAcceptedReport(file: File): boolean {
  const name = file.name.toLowerCase();
  return (
    UPLOAD_EXTENSIONS.some((ext) => name.endsWith(ext)) ||
    file.type === "application/pdf" ||
    file.type === "text/plain"
  );
}

/**
 * POST /api/labs/upload (multipart). Rejects with an ApiError carrying the
 * backend's `detail` string on 400/413/415/503. In mock mode the accepted-type
 * and size gates still apply (same detail wording), then a deterministic
 * simulated pipeline response is returned with no network.
 */
export async function uploadLabReport(file: File): Promise<LabUploadResponse> {
  if (isMock()) {
    if (!isAcceptedReport(file)) {
      throw new ApiError(
        415,
        `unsupported file type '${file.name}'; upload a PDF`,
      );
    }
    if (file.size > MAX_UPLOAD_BYTES) {
      throw new ApiError(413, "file exceeds 25 MB limit");
    }
    if (file.size === 0) {
      throw new ApiError(400, "empty upload");
    }
    // Small deterministic delay so the uploading state is visible/testable.
    await new Promise((resolve) => setTimeout(resolve, 350));
    return buildLabUpload(file.name);
  }

  const form = new FormData();
  form.append("file", file, file.name);
  // NOTE: no content-type header — the browser sets the multipart boundary.
  const res = await fetch(`${API_BASE}/api/labs/upload`, {
    method: "POST",
    body: form,
  });
  if (!res.ok) {
    throw new ApiError(res.status, await errorDetail(res));
  }
  return (await res.json()) as LabUploadResponse;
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
  return fetchJson<SyncState>("/api/sync/status");
}

export async function getModels(): Promise<ModelsResponse> {
  if (isMock()) return MODELS_RESPONSE;
  return fetchJson<ModelsResponse>("/api/chat/models");
}
