"use client";

import { Monitor, Moon, Palette, Sun } from "lucide-react";
import { useTheme } from "next-themes";
import * as React from "react";

import { SectionCard } from "@/components/settings/section-card";
import { cn } from "@/lib/utils";

const OPTIONS = [
  { value: "dark", label: "Dark", icon: Moon },
  { value: "light", label: "Light", icon: Sun },
  { value: "system", label: "System", icon: Monitor },
] as const;

/**
 * Theme selector. Dark is the default (next-themes defaultTheme='dark').
 * Renders a stable state until mounted to avoid a hydration mismatch, since
 * next-themes resolves the active theme on the client.
 */
export function AppearancePanel() {
  const { theme, setTheme } = useTheme();
  const [mounted, setMounted] = React.useState(false);
  React.useEffect(() => setMounted(true), []);

  const active = mounted ? (theme ?? "dark") : "dark";

  return (
    <SectionCard
      icon={Palette}
      title="Appearance"
      description="Dark-first. Choose a theme or follow your system setting."
    >
      <div
        role="radiogroup"
        aria-label="Theme"
        className="grid grid-cols-3 gap-2"
      >
        {OPTIONS.map((opt) => {
          const Icon = opt.icon;
          const selected = active === opt.value;
          return (
            <button
              key={opt.value}
              type="button"
              role="radio"
              aria-checked={selected}
              onClick={() => setTheme(opt.value)}
              className={cn(
                "flex flex-col items-center gap-1.5 rounded-md border px-3 py-3 text-xs font-medium transition-colors",
                "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background",
                selected
                  ? "border-status-info bg-status-info/10 text-foreground"
                  : "border-border text-muted-foreground hover:bg-accent hover:text-accent-foreground",
              )}
            >
              <Icon aria-hidden className="size-4" />
              {opt.label}
            </button>
          );
        })}
      </div>
    </SectionCard>
  );
}
