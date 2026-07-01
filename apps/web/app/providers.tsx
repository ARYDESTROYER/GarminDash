"use client";

import { QueryClientProvider } from "@tanstack/react-query";
import { NuqsAdapter } from "nuqs/adapters/next/app";
import type { ReactNode } from "react";

import { getQueryClient } from "@/app/get-query-client";

/**
 * Client-side providers. The QueryClient is a browser singleton (via
 * getQueryClient) so it survives Suspense render bailouts. NuqsAdapter powers
 * URL-persisted table/filter state on the Labs page.
 */
export function QueryProvider({ children }: { children: ReactNode }) {
  const queryClient = getQueryClient();
  return (
    <QueryClientProvider client={queryClient}>
      <NuqsAdapter>{children}</NuqsAdapter>
    </QueryClientProvider>
  );
}
