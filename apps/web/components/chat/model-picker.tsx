"use client";

import { Check, ChevronsUpDown, Cloud, HardDrive, ShieldAlert } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { cn } from "@/lib/utils";
import type { ModelInfo } from "@/lib/types";

/** Display label for a registry entry: the concrete model id. */
export function modelLabel(m: ModelInfo): string {
  return m.model || m.alias;
}

/** local vs cloud/egress badge for a model registry entry. */
export function ModelChannelBadge({
  model,
  className,
}: {
  model: ModelInfo;
  className?: string;
}) {
  return model.local ? (
    <Badge
      variant="secondary"
      className={cn("text-status-normal", className)}
    >
      <HardDrive aria-hidden />
      Local
    </Badge>
  ) : (
    <Badge
      variant="secondary"
      className={cn("text-status-warning", className)}
    >
      <Cloud aria-hidden />
      Cloud · egress
    </Badge>
  );
}

interface ModelPickerProps {
  models: ModelInfo[];
  value: string;
  onChange: (alias: string) => void;
  disabled?: boolean;
}

/** In-conversation model picker. Dropdown of registry aliases with local/cloud badges. */
export function ModelPicker({
  models,
  value,
  onChange,
  disabled,
}: ModelPickerProps) {
  const selected = models.find((m) => m.alias === value) ?? models[0];

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          variant="outline"
          size="sm"
          disabled={disabled}
          className="h-8 gap-2"
          aria-label="Select assistant model"
        >
          {selected?.local ? (
            <HardDrive aria-hidden className="text-status-normal" />
          ) : (
            <Cloud aria-hidden className="text-status-warning" />
          )}
          <span className="max-w-[10rem] truncate">
            {selected ? modelLabel(selected) : "Model"}
          </span>
          <ChevronsUpDown aria-hidden className="opacity-60" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-72">
        <DropdownMenuLabel>Assistant model</DropdownMenuLabel>
        <DropdownMenuSeparator />
        {models.map((m) => (
          <DropdownMenuItem
            key={m.alias}
            onSelect={() => onChange(m.alias)}
            className="items-start gap-2 py-2"
          >
            <Check
              aria-hidden
              className={cn(
                "mt-0.5",
                m.alias === value ? "opacity-100" : "opacity-0",
              )}
            />
            <div className="flex flex-1 flex-col gap-1">
              <div className="flex items-center justify-between gap-2">
                <span className="font-medium">{modelLabel(m)}</span>
                <ModelChannelBadge model={m} />
              </div>
              <span className="text-micro font-mono text-muted-foreground">
                {m.alias} · {m.provider}
              </span>
              <span className="text-xs text-muted-foreground">
                {m.local
                  ? "Runs on-device. No data leaves this machine."
                  : "Sends your prompt to a third-party API host."}
              </span>
            </div>
          </DropdownMenuItem>
        ))}
        <DropdownMenuSeparator />
        <div className="flex items-start gap-2 px-2 py-1.5 text-xs text-muted-foreground">
          <ShieldAlert aria-hidden className="mt-0.5 size-3.5 shrink-0 text-status-warning" />
          <span>Cloud models require an egress consent confirmation.</span>
        </div>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
