import {
  defaultShouldDehydrateQuery,
  isServer,
  QueryClient,
} from "@tanstack/react-query";

/**
 * Per-request QueryClient on the server, singleton in the browser.
 * staleTime = 60_000 avoids the redundant refetch immediately after SSR
 * hydration (BUILD_CONTRACT §9.1). Never share a client across server requests.
 */
function makeQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 60_000,
        refetchOnWindowFocus: false,
        retry: 1,
      },
      dehydrate: {
        // Include pending queries so streamed prefetches hydrate correctly.
        shouldDehydrateQuery: (query) =>
          defaultShouldDehydrateQuery(query) ||
          query.state.status === "pending",
      },
    },
  });
}

let browserQueryClient: QueryClient | undefined;

export function getQueryClient(): QueryClient {
  if (isServer) {
    // Server: always a fresh client per request.
    return makeQueryClient();
  }
  // Browser: reuse a module singleton to survive Suspense render bailouts.
  browserQueryClient ??= makeQueryClient();
  return browserQueryClient;
}
