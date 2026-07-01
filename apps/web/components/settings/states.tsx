import { AlertCircle, Inbox } from "lucide-react";
import type { ReactNode } from "react";

/** Inline error state used inside a Settings panel body. */
export function PanelError({ message }: { message?: string }) {
  return (
    <div
      role="alert"
      className="flex items-start gap-2 rounded-md border border-status-critical/40 bg-status-critical/5 px-3 py-2.5 text-sm text-status-critical"
    >
      <AlertCircle aria-hidden className="mt-0.5 size-4 shrink-0" />
      <span>{message ?? "Failed to load. Try again."}</span>
    </div>
  );
}

/** Inline empty state used inside a Settings panel body. */
export function PanelEmpty({ children }: { children: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-2 py-6 text-center text-sm text-muted-foreground">
      <Inbox aria-hidden className="size-5" />
      <p>{children}</p>
    </div>
  );
}
