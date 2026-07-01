import { LifeBuoy, Phone } from "lucide-react";

import { StatusBadge } from "@/components/status";
import { Card, CardContent } from "@/components/ui/card";

/**
 * Crisis-safety card. GarminDash's LLM gateway runs a crisis short-circuit
 * (llm/safety.py) BEFORE any model call: if a message signals self-harm or an
 * acute medical emergency, the assistant does not attempt clinical advice — it
 * surfaces this card with human help lines instead. This component documents
 * and renders that behavior in the chat surface.
 */
export function CrisisSafetyCard({ inline = false }: { inline?: boolean }) {
  return (
    <Card className="border-status-critical/50 bg-status-critical/5">
      <CardContent className="flex flex-col gap-2 p-4">
        <div className="flex items-center gap-2">
          <LifeBuoy aria-hidden className="size-5 text-status-critical" />
          <p className="text-sm font-semibold">
            {inline ? "This looks like a crisis" : "Crisis safety"}
          </p>
          <StatusBadge status="critical" label="Safety" className="ml-auto" />
        </div>
        <p className="text-sm text-muted-foreground">
          {inline
            ? "The assistant is paused for this message. If you are in danger or thinking about harming yourself, please reach out to a person right now — you deserve support from a human, not a chatbot."
            : "If a message signals self-harm or a medical emergency, the assistant short-circuits before any model call and shows crisis resources instead of clinical advice."}
        </p>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm">
          <span className="inline-flex items-center gap-1.5 font-medium">
            <Phone aria-hidden className="size-3.5 text-status-critical" />
            US &amp; Canada: 988
          </span>
          <span className="inline-flex items-center gap-1.5 text-muted-foreground">
            <Phone aria-hidden className="size-3.5" />
            Emergency services: 911 / local
          </span>
        </div>
      </CardContent>
    </Card>
  );
}
