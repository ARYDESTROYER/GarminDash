import { HardDrive, KeyRound, ShieldQuestion, Siren } from "lucide-react";
import type { LucideIcon } from "lucide-react";

import { SectionCard } from "@/components/settings/section-card";

const POINTS: Array<{ icon: LucideIcon; title: string; body: string }> = [
  {
    icon: HardDrive,
    title: "Local-first by default",
    body: "Your health data is stored and analysed on this device. Nothing is uploaded unless you explicitly opt a cloud provider in above.",
  },
  {
    icon: KeyRound,
    title: "You hold the switch",
    body: "Cloud providers are off until you turn them on. Turning a provider off immediately stops all future egress to it.",
  },
  {
    icon: Siren,
    title: "Full egress audit",
    body: "Every request that leaves this device is logged in the egress table above — provider, model, host, and token counts — so there are no surprises.",
  },
];

export function PrivacyExplainer() {
  return (
    <SectionCard
      icon={ShieldQuestion}
      title="How your data is handled"
      description="Privacy model for GarminDash in plain language."
    >
      <ul className="space-y-3">
        {POINTS.map((p) => {
          const Icon = p.icon;
          return (
            <li key={p.title} className="flex gap-3">
              <span className="mt-0.5 flex size-7 shrink-0 items-center justify-center rounded-md bg-status-normal/10 text-status-normal">
                <Icon aria-hidden className="size-4" />
              </span>
              <div className="space-y-0.5">
                <p className="text-sm font-medium">{p.title}</p>
                <p className="text-xs leading-relaxed text-muted-foreground">
                  {p.body}
                </p>
              </div>
            </li>
          );
        })}
      </ul>
    </SectionCard>
  );
}
