"use client";

/**
 * Lab report upload: dropzone card + post-upload review panel.
 *
 * The dropzone accepts one PDF/TXT (25 MB cap, mirrored from the backend) via
 * drag-and-drop or click-to-browse and POSTs it multipart to /api/labs/upload
 * (simulated deterministically in mock mode — see lib/api.uploadLabReport).
 * On success an expanding review section renders the processed report:
 * metadata, summary chips, and per-panel analyte rows with confidence /
 * verification-status badges and review reasons — matching the inline
 * review-panel patterns used elsewhere on the Labs page. Errors surface the
 * backend's `detail` string (415/413/400/503).
 */

import {
  AlertCircle,
  FileText,
  FileUp,
  Loader2,
  RotateCcw,
  ScanLine,
} from "lucide-react";
import * as React from "react";

import { StatusBadge } from "@/components/status";
import { Button } from "@/components/ui/button";
import {
  confidenceStatus,
  formatRefRange,
  interpretationLabel,
  interpretationStatus,
  panelLabel,
  VERIFICATION_META,
} from "@/components/labs/lib";
import { MAX_UPLOAD_BYTES } from "@/lib/api";
import { useUploadLabReport } from "@/lib/queries";
import { formatDate } from "@/lib/format";
import type { LabUploadResponse, LabUploadRow } from "@/lib/types";
import { cn } from "@/lib/utils";

/** Human wording for pipeline review reasons. */
const REVIEW_REASON_LABELS: Record<string, string> = {
  no_loinc_match: "No LOINC match",
  low_confidence: "Low extraction confidence",
  unit_uncertain: "Unit uncertain",
  range_missing: "Reference range missing",
  value_out_of_plausible_range: "Value outside plausible range",
};

function reasonLabel(reason: string): string {
  return REVIEW_REASON_LABELS[reason] ?? reason.replaceAll("_", " ");
}

const VENDOR_LABELS: Record<string, string> = {
  labcorp: "LabCorp",
  quest: "Quest Diagnostics",
  lis: "Hospital LIS",
  unknown: "Unknown vendor",
};

// --------------------------------------------------------------------------
// Dropzone
// --------------------------------------------------------------------------

function Dropzone({
  onFile,
  uploading,
  filename,
}: {
  onFile: (file: File) => void;
  uploading: boolean;
  filename: string | null;
}) {
  const inputRef = React.useRef<HTMLInputElement>(null);
  const [dragActive, setDragActive] = React.useState(false);

  const openPicker = () => {
    if (!uploading) inputRef.current?.click();
  };

  return (
    <div
      role="button"
      tabIndex={0}
      aria-label="Upload a lab report: PDF or TXT, up to 25 MB"
      aria-busy={uploading}
      data-testid="lab-upload-dropzone"
      onClick={openPicker}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          openPicker();
        }
      }}
      onDragOver={(e) => {
        e.preventDefault();
        setDragActive(true);
      }}
      onDragLeave={() => setDragActive(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDragActive(false);
        const file = e.dataTransfer.files?.[0];
        if (file && !uploading) onFile(file);
      }}
      className={cn(
        "group flex cursor-pointer flex-col items-center justify-center gap-2.5 rounded-lg",
        "border border-dashed bg-card p-8 text-center shadow-sm",
        "motion-safe:transition-[border-color,background-color,box-shadow] motion-safe:duration-200",
        "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background",
        dragActive
          ? "border-primary bg-primary/5 shadow-md"
          : "border-border hover:border-primary/60 hover:bg-muted/30 hover:shadow-md",
        uploading && "pointer-events-none opacity-80",
      )}
    >
      <input
        ref={inputRef}
        type="file"
        accept=".pdf,.txt,application/pdf,text/plain"
        className="sr-only"
        aria-label="Choose a lab report file"
        tabIndex={-1}
        onChange={(e) => {
          const file = e.target.files?.[0];
          if (file) onFile(file);
          e.target.value = ""; // allow re-selecting the same file
        }}
      />
      <span
        aria-hidden
        className={cn(
          "flex size-11 items-center justify-center rounded-full border border-border bg-muted/60",
          "motion-safe:transition-colors group-hover:border-primary/50 group-hover:text-primary",
          dragActive && "border-primary/60 text-primary",
        )}
      >
        {uploading ? (
          <Loader2 className="size-5 animate-spin" />
        ) : (
          <FileUp className="size-5" />
        )}
      </span>
      {uploading ? (
        <div className="space-y-0.5">
          <p className="text-sm font-medium">Processing {filename}…</p>
          <p className="text-micro text-muted-foreground">
            Extract → parse → LOINC code → panel categorize
          </p>
        </div>
      ) : (
        <div className="space-y-0.5">
          <p className="text-sm font-medium">
            {dragActive ? "Drop to upload" : "Drop a lab report here"}
          </p>
          <p className="text-xs text-muted-foreground">
            or{" "}
            <span className="font-medium text-primary underline-offset-2 group-hover:underline">
              browse files
            </span>{" "}
            — PDF or TXT, up to 25 MB
          </p>
        </div>
      )}
    </div>
  );
}

// --------------------------------------------------------------------------
// Review panel (post-upload)
// --------------------------------------------------------------------------

function SummaryChips({ data }: { data: LabUploadResponse }) {
  const s = data.summary;
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <StatusBadge status="info" label={`${s.analytes_total} analytes`} variant="soft" />
      <StatusBadge status="normal" label={`${s.coded} coded`} variant="soft" />
      <StatusBadge
        status={s.needs_review > 0 ? "warning" : "normal"}
        label={`${s.needs_review} need review`}
        variant="soft"
      />
      {s.uncoded > 0 ? (
        <StatusBadge status="warning" label={`${s.uncoded} uncoded`} variant="soft" />
      ) : null}
      <StatusBadge
        status="info"
        label={`${s.unmatched_lines.length} unmatched lines`}
        variant="soft"
      />
    </div>
  );
}

function MetaField({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="space-y-0.5">
      <dt className="text-micro-caps text-muted-foreground">{label}</dt>
      <dd className="text-sm font-medium">{children}</dd>
    </div>
  );
}

function UploadRow({ row }: { row: LabUploadRow }) {
  const meta = VERIFICATION_META[row.verification_status];
  return (
    <li className="grid grid-cols-2 gap-x-3 gap-y-1.5 px-3 py-2.5 sm:grid-cols-[minmax(0,1.4fr)_auto_auto_1fr] sm:items-center">
      <div className="col-span-2 min-w-0 sm:col-span-1">
        <p className="truncate text-sm font-medium">{row.display}</p>
        <p className="text-micro font-mono text-muted-foreground">
          {row.analyte_code ?? "uncoded"}
        </p>
      </div>
      <div className="tabular-nums">
        <span className="text-sm font-semibold">
          {row.value != null ? String(row.value) : "—"}
        </span>{" "}
        <span className="text-xs text-muted-foreground">{row.unit}</span>
        <p className="text-micro tabular-nums text-muted-foreground">
          ref {formatRefRange({ ref_low: row.ref_low, ref_high: row.ref_high, ref_text: null })}
        </p>
      </div>
      <div className="flex flex-wrap items-center gap-1.5 justify-self-end sm:justify-self-auto">
        <StatusBadge
          status={interpretationStatus(row.interpretation)}
          label={interpretationLabel(row.interpretation)}
          variant="soft"
        />
        <StatusBadge
          status={confidenceStatus(row.confidence)}
          label={`${Math.round(row.confidence * 100)}%`}
          variant="soft"
        />
        <StatusBadge status={meta.level} label={meta.label} variant="soft" />
      </div>
      <div className="col-span-2 flex flex-wrap gap-1 sm:col-span-1">
        {row.review_reasons.map((reason) => (
          <span
            key={reason}
            className="inline-flex items-center rounded border border-status-warning/40 bg-status-warning/10 px-1.5 py-0.5 text-micro text-status-warning"
          >
            {reasonLabel(reason)}
          </span>
        ))}
      </div>
    </li>
  );
}

function UploadReview({ data, onReset }: { data: LabUploadResponse; onReset: () => void }) {
  const { report } = data;

  // Group rows by panel (API field), preserving pipeline order; uncoded → other.
  const groups = React.useMemo(() => {
    const map = new Map<string, LabUploadRow[]>();
    for (const row of data.results) {
      const key = row.panel ?? "other";
      const list = map.get(key) ?? [];
      list.push(row);
      map.set(key, list);
    }
    return Array.from(map.entries());
  }, [data.results]);

  return (
    <section
      aria-label="Uploaded report review"
      data-testid="lab-upload-review"
      className="animate-rise space-y-4 rounded-lg border border-border bg-card p-4 shadow-sm"
    >
      {/* Report metadata */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <span className="flex size-9 items-center justify-center rounded-md border border-border bg-muted/60">
            <FileText aria-hidden className="size-4 text-muted-foreground" />
          </span>
          <div>
            <h3 className="text-sm font-semibold">
              {report.lab_name ?? report.filename}
            </h3>
            <p className="text-xs text-muted-foreground">
              {report.filename} · uploaded {formatDate(report.uploaded_at)}
            </p>
          </div>
        </div>
        <Button size="sm" variant="outline" onClick={onReset} className="gap-1.5">
          <RotateCcw aria-hidden />
          Upload another
        </Button>
      </div>

      <dl className="grid grid-cols-2 gap-3 rounded-md border border-border bg-muted/30 p-3 sm:grid-cols-4">
        <MetaField label="Vendor">
          {VENDOR_LABELS[report.vendor] ?? report.vendor}
        </MetaField>
        <MetaField label="Report date">
          {report.report_date ? formatDate(report.report_date) : "—"}
        </MetaField>
        <MetaField label="Parser">
          <span className="inline-flex items-center gap-1">
            <ScanLine aria-hidden className="size-3.5 text-muted-foreground" />
            {report.parser}
          </span>
        </MetaField>
        <MetaField label="Pages">
          {report.page_count}
          {report.pages_scanned ? ` (${report.pages_scanned} scanned)` : ""}
        </MetaField>
      </dl>

      {report.note ? (
        <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
          <AlertCircle aria-hidden className="size-3.5 shrink-0" />
          {report.note}
        </p>
      ) : null}

      <SummaryChips data={data} />

      {/* Results grouped by panel */}
      <div className="space-y-3">
        {groups.map(([panel, rows]) => (
          <div key={panel} className="overflow-hidden rounded-md border border-border">
            <div className="bg-muted/40 px-3 py-1.5 text-micro-caps font-semibold text-muted-foreground">
              {panelLabel(panel)}
              <span className="ml-1.5 font-normal normal-case tracking-normal">
                · {rows.length}
              </span>
            </div>
            <ul className="divide-y divide-border">
              {rows.map((row, i) => (
                <UploadRow key={`${row.analyte_code ?? row.analyte_name}-${i}`} row={row} />
              ))}
            </ul>
          </div>
        ))}
      </div>

      {data.summary.unmatched_lines.length > 0 ? (
        <details className="rounded-md border border-dashed border-border p-3">
          <summary className="cursor-pointer text-xs font-medium text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
            Unmatched lines ({data.summary.unmatched_lines.length})
          </summary>
          <ul className="mt-2 space-y-1">
            {data.summary.unmatched_lines.map((line) => (
              <li key={line} className="text-micro font-mono text-muted-foreground">
                {line}
              </li>
            ))}
          </ul>
        </details>
      ) : null}
    </section>
  );
}

// --------------------------------------------------------------------------
// Card (dropzone + states + review)
// --------------------------------------------------------------------------

export function LabUploadCard() {
  const upload = useUploadLabReport();
  const [localError, setLocalError] = React.useState<string | null>(null);
  const [filename, setFilename] = React.useState<string | null>(null);

  const handleFile = (file: File) => {
    setLocalError(null);
    if (file.size > MAX_UPLOAD_BYTES) {
      // Fast client-side gate; same wording as the backend's 413 detail.
      setLocalError("file exceeds 25 MB limit");
      return;
    }
    setFilename(file.name);
    upload.mutate(file);
  };

  const errorMessage =
    localError ??
    (upload.isError
      ? upload.error instanceof Error
        ? upload.error.message
        : "Upload failed"
      : null);

  if (upload.isSuccess && upload.data) {
    return <UploadReview data={upload.data} onReset={() => upload.reset()} />;
  }

  return (
    <section aria-label="Upload lab report" className="space-y-2">
      <Dropzone onFile={handleFile} uploading={upload.isPending} filename={filename} />
      {errorMessage ? (
        <p
          role="alert"
          data-testid="lab-upload-error"
          className="flex items-center gap-1.5 text-xs text-status-critical"
        >
          <AlertCircle aria-hidden className="size-3.5 shrink-0" />
          {errorMessage}
        </p>
      ) : null}
    </section>
  );
}
