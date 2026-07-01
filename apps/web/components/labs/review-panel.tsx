"use client";

/**
 * Inline verify workflow + review form, rendered inside an expanded row.
 *
 * Verify actions map to FHIR Observation.status transitions (BUILD_CONTRACT):
 *   Approve  → "final"            (preliminary/registered → final)
 *   Edit     → "amended"          (value/unit change)
 *   Reject   → "entered-in-error"
 * calling POST /api/labs/{id}/verify via useVerifyLab (mock returns ok).
 *
 * Preliminary rows get a fuller review form: UCUM unit dropdown + LOINC field
 * + PDF-snippet placeholder, plus a confidence read-out.
 */

import { Check, FileText, Pencil, Undo2, X } from "lucide-react";
import * as React from "react";

import { StatusBadge } from "@/components/status";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { useVerifyLab } from "@/lib/queries";
import type { LabResult, LabVerifyRequest } from "@/lib/types";
import {
  confidenceStatus,
  formatRefRange,
  interpretationLabel,
  interpretationStatus,
  isPreliminary,
  UCUM_UNITS,
} from "@/components/labs/lib";

function LoincField({
  code,
  onChange,
}: {
  code: string;
  onChange: (v: string) => void;
}) {
  return (
    <label className="flex flex-col gap-1 text-xs">
      <span className="font-medium text-muted-foreground">LOINC code</span>
      <Input
        value={code}
        onChange={(e) => onChange(e.target.value)}
        placeholder="e.g. 2093-3"
        inputMode="text"
        className="h-8 font-mono text-xs"
      />
    </label>
  );
}

export function ReviewPanel({ row }: { row: LabResult }) {
  const verify = useVerifyLab();
  const preliminary = isPreliminary(row);

  const [editing, setEditing] = React.useState(false);
  const [value, setValue] = React.useState(row.value?.toString() ?? "");
  const [unit, setUnit] = React.useState(row.unit);
  const [loinc, setLoinc] = React.useState(row.analyte_code);

  const submit = React.useCallback(
    (body: LabVerifyRequest) => {
      verify.mutate({ id: row.id, body });
    },
    [row.id, verify],
  );

  const pending = verify.isPending;

  return (
    <div className="space-y-4 rounded-md border border-border bg-muted/30 p-4">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="font-medium">{row.display}</span>
        <StatusBadge
          status={interpretationStatus(row.interpretation)}
          label={interpretationLabel(row.interpretation)}
          variant="soft"
        />
        {preliminary ? (
          <StatusBadge status="warning" label="Needs review" variant="soft" />
        ) : null}
      </div>

      {/* Preliminary review form: UCUM + LOINC + PDF snippet placeholder. */}
      {preliminary ? (
        <div className="grid gap-3 md:grid-cols-2">
          <div className="space-y-3">
            <div className="grid grid-cols-2 gap-3">
              <label className="flex flex-col gap-1 text-xs">
                <span className="font-medium text-muted-foreground">Value</span>
                <Input
                  value={value}
                  onChange={(e) => setValue(e.target.value)}
                  inputMode="decimal"
                  className="h-8"
                />
              </label>
              <label className="flex flex-col gap-1 text-xs">
                <span className="font-medium text-muted-foreground">
                  Unit (UCUM)
                </span>
                <Select value={unit} onValueChange={setUnit}>
                  <SelectTrigger className="h-8 text-xs" aria-label="UCUM unit">
                    <SelectValue placeholder="Select unit" />
                  </SelectTrigger>
                  <SelectContent>
                    {UCUM_UNITS.map((u) => (
                      <SelectItem key={u.code} value={u.code}>
                        {u.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </label>
            </div>
            <LoincField code={loinc} onChange={setLoinc} />
            <div className="flex items-center gap-2 text-xs text-muted-foreground">
              <span>Extraction confidence</span>
              <StatusBadge
                status={confidenceStatus(row.confidence)}
                label={`${Math.round(row.confidence * 100)}%`}
                variant="soft"
              />
              <span>· reference {formatRefRange(row)}</span>
            </div>
          </div>

          {/* PDF-snippet placeholder — where the source clipping would render. */}
          <div className="flex min-h-[120px] flex-col rounded-md border border-dashed border-border bg-background/50 p-3">
            <div className="mb-2 flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
              <FileText aria-hidden className="size-3.5" />
              Source PDF snippet
            </div>
            <div className="flex flex-1 items-center justify-center rounded bg-muted/40 text-center text-xs text-muted-foreground">
              Extracted clipping preview
              <br />
              (attached on real ingest)
            </div>
          </div>
        </div>
      ) : editing ? (
        <div className="grid max-w-md grid-cols-2 gap-3">
          <label className="flex flex-col gap-1 text-xs">
            <span className="font-medium text-muted-foreground">Value</span>
            <Input
              value={value}
              onChange={(e) => setValue(e.target.value)}
              inputMode="decimal"
              className="h-8"
            />
          </label>
          <label className="flex flex-col gap-1 text-xs">
            <span className="font-medium text-muted-foreground">
              Unit (UCUM)
            </span>
            <Select value={unit} onValueChange={setUnit}>
              <SelectTrigger className="h-8 text-xs" aria-label="UCUM unit">
                <SelectValue placeholder="Select unit" />
              </SelectTrigger>
              <SelectContent>
                {UCUM_UNITS.map((u) => (
                  <SelectItem key={u.code} value={u.code}>
                    {u.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </label>
        </div>
      ) : null}

      {/* Action bar. */}
      <div className="flex flex-wrap items-center gap-2">
        {editing || preliminary ? (
          <Button
            size="sm"
            onClick={() => {
              const num = Number(value);
              submit({
                status: "amended",
                ...(Number.isFinite(num) ? { value: num } : {}),
                unit,
              });
              setEditing(false);
            }}
            disabled={pending}
          >
            <Pencil aria-hidden />
            Save edit
          </Button>
        ) : (
          <Button
            size="sm"
            variant="outline"
            onClick={() => setEditing(true)}
            disabled={pending}
          >
            <Pencil aria-hidden />
            Edit value / unit
          </Button>
        )}

        <Button
          size="sm"
          className="bg-status-normal text-status-normal-foreground hover:bg-status-normal/90"
          onClick={() => submit({ status: "final" })}
          disabled={pending}
        >
          <Check aria-hidden />
          Approve → final
        </Button>

        <Button
          size="sm"
          variant="outline"
          className="border-status-critical text-status-critical hover:bg-status-critical/10"
          onClick={() => submit({ status: "entered-in-error" })}
          disabled={pending}
        >
          <X aria-hidden />
          Reject
        </Button>

        {editing ? (
          <Button
            size="sm"
            variant="ghost"
            onClick={() => {
              setEditing(false);
              setValue(row.value?.toString() ?? "");
              setUnit(row.unit);
            }}
            disabled={pending}
          >
            <Undo2 aria-hidden />
            Cancel
          </Button>
        ) : null}

        {verify.isSuccess ? (
          <span
            role="status"
            className="inline-flex items-center gap-1 text-xs text-status-normal"
          >
            <Check aria-hidden className="size-3.5" />
            Saved
          </span>
        ) : null}
        {verify.isError ? (
          <span
            role="alert"
            className="inline-flex items-center gap-1 text-xs text-status-critical"
          >
            <X aria-hidden className="size-3.5" />
            Failed — retry
          </span>
        ) : null}
      </div>
    </div>
  );
}
