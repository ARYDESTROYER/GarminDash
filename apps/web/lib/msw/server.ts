import { setupServer } from "msw/node";

import { handlers } from "@/lib/msw/handlers";

/** Node-side MSW server for SSR interception under Playwright (workers:1). */
export const server = setupServer(...handlers);
