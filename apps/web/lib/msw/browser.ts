import { setupWorker } from "msw/browser";

import { handlers } from "@/lib/msw/handlers";

/** Browser-side MSW worker (started from a client entrypoint if needed). */
export const worker = setupWorker(...handlers);
