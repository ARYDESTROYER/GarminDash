/**
 * MSW 2.x request handlers matching the BUILD_CONTRACT API shapes. They resolve
 * against the same deterministic mock dataset the app uses in mock mode, so
 * Playwright/SSR sees identical data whether it hits lib/api or the network.
 *
 * Each endpoint is registered for both the absolute SSR URL and the relative
 * browser URL so interception works in Node (Playwright) and the browser.
 */

import { http, HttpResponse, type HttpHandler } from "msw";

import {
  buildConsent,
  buildEgress,
  buildLabs,
  buildLabUpload,
  buildTimeseries,
  buildToday,
  MODELS_RESPONSE,
  buildSyncState,
} from "@/lib/mock/dataset";
import type {
  ConsentEntry,
  LabResult,
  LabVerifyRequest,
} from "@/lib/types";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";

type Method = "get" | "post" | "put";

/** Build a handler for a path on both the absolute and relative origin. */
function route(
  method: Method,
  path: string,
  resolver: Parameters<typeof http.get>[1],
): HttpHandler[] {
  return [http[method](`${API_BASE}${path}`, resolver), http[method](path, resolver)];
}

function filterLabs(rawUrl: string): LabResult[] {
  const params = new URL(rawUrl).searchParams;
  const panel = params.get("panel");
  const status = params.get("status");
  let results = buildLabs();
  if (panel) results = results.filter((r) => r.panel === panel);
  if (status) {
    results = results.filter((r) => r.verification_status === status);
  }
  return results;
}

export const handlers: HttpHandler[] = [
  ...route("get", "/api/metrics/timeseries", ({ request }) => {
    const url = new URL(request.url);
    const loinc = url.searchParams.get("loinc") ?? "8867-4";
    return HttpResponse.json(buildTimeseries(loinc));
  }),

  ...route("get", "/api/metrics/today", () =>
    HttpResponse.json(buildToday()),
  ),

  ...route("get", "/api/labs", ({ request }) =>
    HttpResponse.json({ results: filterLabs(request.url) }),
  ),

  ...route("post", "/api/labs/:id/verify", async ({ request }) => {
    const body = (await request.json()) as LabVerifyRequest;
    return HttpResponse.json({ ok: true, status: body.status });
  }),

  ...route("get", "/api/settings/consent", () =>
    HttpResponse.json(buildConsent()),
  ),

  ...route("put", "/api/settings/consent", async ({ request }) => {
    const body = (await request.json()) as ConsentEntry[];
    return HttpResponse.json(body);
  }),

  ...route("get", "/api/settings/egress", () =>
    HttpResponse.json({ events: buildEgress() }),
  ),

  ...route("get", "/api/sync/status", () =>
    HttpResponse.json(buildSyncState()),
  ),

  ...route("get", "/api/chat/models", () =>
    HttpResponse.json(MODELS_RESPONSE),
  ),

  ...route("post", "/api/labs/upload", () =>
    HttpResponse.json(buildLabUpload("report.pdf"), { status: 201 }),
  ),
];
