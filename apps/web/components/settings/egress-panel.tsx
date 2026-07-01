"use client";

import { ArrowUpFromLine, Radio } from "lucide-react";
import * as React from "react";

import { SectionCard } from "@/components/settings/section-card";
import { PanelEmpty, PanelError } from "@/components/settings/states";
import { providerMeta } from "@/components/settings/provider-meta";
import { StatusBadge } from "@/components/status";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { formatDateTime, formatNumber, formatRelative } from "@/lib/format";
import { useEgress } from "@/lib/queries";

function TableSkeleton() {
  return (
    <div className="space-y-2 py-1">
      {Array.from({ length: 4 }).map((_, i) => (
        <Skeleton key={i} className="h-8 w-full" />
      ))}
    </div>
  );
}

export function EgressPanel() {
  const { data, isPending, isError, refetch } = useEgress();

  const events = React.useMemo(() => data?.events ?? [], [data]);
  const totals = React.useMemo(
    () =>
      events.reduce(
        (acc, e) => ({
          input: acc.input + e.input_tokens,
          output: acc.output + e.output_tokens,
        }),
        { input: 0, output: 0 },
      ),
    [events],
  );

  return (
    <SectionCard
      icon={ArrowUpFromLine}
      title="Egress transparency"
      description="Every request that left this device through the LLM gateway."
      contentClassName="p-0"
      action={
        events.length > 0 ? (
          <span className="text-xs text-muted-foreground">
            {formatNumber(totals.input + totals.output)} tokens ·{" "}
            {events.length} events
          </span>
        ) : null
      }
    >
      <div className="px-4 pb-4">
        {isError ? (
          <div className="space-y-2 pt-2">
            <PanelError message="Couldn't load the egress log." />
            <button
              type="button"
              onClick={() => void refetch()}
              className="text-xs font-medium text-status-info underline-offset-2 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              Retry
            </button>
          </div>
        ) : isPending ? (
          <TableSkeleton />
        ) : events.length === 0 ? (
          <PanelEmpty>
            Nothing has left this device. All inference has run locally.
          </PanelEmpty>
        ) : (
          <div className="overflow-hidden rounded-md border border-border">
            <Table>
              <TableHeader>
                <TableRow className="bg-muted/40 hover:bg-muted/40">
                  <TableHead>When</TableHead>
                  <TableHead>Provider</TableHead>
                  <TableHead>Model</TableHead>
                  <TableHead>Host</TableHead>
                  <TableHead className="text-right">In</TableHead>
                  <TableHead className="text-right">Out</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {events.map((e, i) => {
                  const meta = providerMeta(e.provider);
                  return (
                    <TableRow key={`${e.at}-${i}`}>
                      <TableCell
                        className="whitespace-nowrap font-medium"
                        title={formatDateTime(e.at)}
                      >
                        {formatRelative(e.at)}
                      </TableCell>
                      <TableCell>
                        <StatusBadge
                          status="info"
                          label={meta.label}
                          variant="soft"
                        />
                      </TableCell>
                      <TableCell className="font-mono text-xs text-muted-foreground">
                        {e.model}
                      </TableCell>
                      <TableCell className="whitespace-nowrap font-mono text-xs">
                        <span className="inline-flex items-center gap-1">
                          <Radio
                            aria-hidden
                            className="size-3 text-status-info"
                          />
                          {e.host}
                        </span>
                      </TableCell>
                      <TableCell className="text-right font-mono text-xs tabular-nums">
                        {formatNumber(e.input_tokens)}
                      </TableCell>
                      <TableCell className="text-right font-mono text-xs tabular-nums">
                        {formatNumber(e.output_tokens)}
                      </TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          </div>
        )}
      </div>
    </SectionCard>
  );
}
