"use client";

/**
 * n-of-1 Correlation explorer.
 *
 * Pick metric X and metric Y from the available Garmin/derived timeseries,
 * inner-join them by source-local calendar day, then compute — entirely on the
 * device — Spearman (headline), Pearson, OLS R²/slope, n, a Fisher-z 95% CI,
 * and a lagged cross-correlation over ±30 days. "Correlation ≠ causation" is a
 * first-class framing element; small-n results are gated and annotated.
 */

import { Activity, GitCompareArrows, Info, TriangleAlert } from "lucide-react";
import * as React from "react";

import { LagChart } from "@/components/correlations/lag-chart";
import {
  ScatterCorrelationChart,
  type ScatterDatum,
} from "@/components/correlations/scatter-chart";
import {
  correlationPValue,
  fisherCI,
  fmtCoef,
  laggedCrossCorrelation,
  ols,
  pearson,
  spearman,
  type LagPoint,
} from "@/components/correlations/stats";
import { StatusBadge } from "@/components/status";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { AVAILABLE_TIMESERIES } from "@/lib/mock/dataset";
import type { StatusLevel } from "@/lib/types";
import { useTimeseries } from "@/lib/queries";
import { cn } from "@/lib/utils";

// ---------------------------------------------------------------------------
// Metric catalog. In mock mode AVAILABLE_TIMESERIES is the source of truth; it
// mirrors what the backend timeseries endpoint would expose per LOINC.
// ---------------------------------------------------------------------------

interface MetricOption {
  loinc: string;
  display: string;
  unit: string;
  isOfficial: boolean;
}

const METRICS: MetricOption[] = AVAILABLE_TIMESERIES;

const DEFAULT_X = "GD-HRV-RMSSD"; // HRV
const DEFAULT_Y = "GD-READINESS"; // Readiness

const MAX_LAG = 30;
/** Below this joined-day count we gate the headline as unreliable. */
const MIN_N = 10;
/** Per-lag reliability floor for the cross-correlation bars. */
const MIN_LAG_N = 10;

// ---------------------------------------------------------------------------
// Alignment.
// ---------------------------------------------------------------------------

interface Aligned {
  scatter: ScatterDatum[];
  xs: number[];
  ys: number[];
}

interface Analysis {
  n: number;
  spearman: number;
  pearson: number;
  fit: { m: number; b: number; r2: number };
  ci: { lower: number; upper: number };
  p: number;
  line: { x1: number; y1: number; x2: number; y2: number } | null;
  lags: LagPoint[];
  peakLag: number | null;
}

const MS_PER_DAY = 86_400_000;
const dayKey = (ms: number) => Math.floor(ms / MS_PER_DAY);

/** Inner-join two [epoch_ms, value] series on their calendar day. */
function align(
  xPoints: Array<[number, number]>,
  yPoints: Array<[number, number]>,
): Aligned {
  const yByDay = new Map<number, number>();
  for (const [ms, v] of yPoints) yByDay.set(dayKey(ms), v);
  const scatter: ScatterDatum[] = [];
  const xs: number[] = [];
  const ys: number[] = [];
  for (const [ms, xv] of xPoints) {
    const k = dayKey(ms);
    const yv = yByDay.get(k);
    if (yv == null || Number.isNaN(xv) || Number.isNaN(yv)) continue;
    scatter.push({ x: xv, y: yv, t: k * MS_PER_DAY });
    xs.push(xv);
    ys.push(yv);
  }
  return { scatter, xs, ys };
}

// ---------------------------------------------------------------------------
// Strength labelling (magnitude -> qualitative + status channel).
// ---------------------------------------------------------------------------

function strength(absR: number): { label: string; level: StatusLevel } {
  if (!Number.isFinite(absR)) return { label: "n/a", level: "info" };
  if (absR >= 0.7) return { label: "Strong", level: "normal" };
  if (absR >= 0.4) return { label: "Moderate", level: "info" };
  if (absR >= 0.2) return { label: "Weak", level: "warning" };
  return { label: "Negligible", level: "warning" };
}

// ---------------------------------------------------------------------------
// Small presentational helpers.
// ---------------------------------------------------------------------------

function Stat({
  label,
  value,
  sub,
  emphasis,
}: {
  label: string;
  value: React.ReactNode;
  sub?: React.ReactNode;
  emphasis?: boolean;
}) {
  return (
    <div className="rounded-md border border-border/70 bg-muted/30 px-3 py-2">
      <div className="text-[11px] font-medium uppercase tracking-wide text-muted-foreground">
        {label}
      </div>
      <div
        className={cn(
          "mt-0.5 tabular-nums",
          emphasis ? "text-2xl font-semibold" : "text-lg font-medium",
        )}
      >
        {value}
      </div>
      {sub ? (
        <div className="mt-0.5 text-xs text-muted-foreground">{sub}</div>
      ) : null}
    </div>
  );
}

function MetricPicker({
  label,
  value,
  exclude,
  onChange,
}: {
  label: string;
  value: string;
  exclude: string;
  onChange: (loinc: string) => void;
}) {
  return (
    <label className="flex min-w-0 flex-1 flex-col gap-1">
      <span className="text-xs font-medium text-muted-foreground">{label}</span>
      <Select value={value} onValueChange={onChange}>
        <SelectTrigger aria-label={label} className="w-full">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {METRICS.map((m) => (
            <SelectItem key={m.loinc} value={m.loinc} disabled={m.loinc === exclude}>
              {m.display}
              {m.unit && m.unit !== "{score}" ? (
                <span className="ml-1 text-muted-foreground">({m.unit})</span>
              ) : null}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </label>
  );
}

// ---------------------------------------------------------------------------
// Main component.
// ---------------------------------------------------------------------------

export function CorrelationExplorer() {
  const [xLoinc, setXLoinc] = React.useState(DEFAULT_X);
  const [yLoinc, setYLoinc] = React.useState(DEFAULT_Y);

  const xMeta = METRICS.find((m) => m.loinc === xLoinc) ?? METRICS[0]!;
  const yMeta = METRICS.find((m) => m.loinc === yLoinc) ?? METRICS[1] ?? METRICS[0]!;

  const xQuery = useTimeseries({ loinc: xLoinc });
  const yQuery = useTimeseries({ loinc: yLoinc });

  const isLoading = xQuery.isLoading || yQuery.isLoading;
  const isError = xQuery.isError || yQuery.isError;

  const aligned = React.useMemo<Aligned | null>(() => {
    if (!xQuery.data || !yQuery.data) return null;
    return align(xQuery.data.points, yQuery.data.points);
  }, [xQuery.data, yQuery.data]);

  const analysis = React.useMemo<Analysis | null>(() => {
    if (!aligned) return null;
    const { xs, ys } = aligned;
    const n = xs.length;
    const sp = spearman(xs, ys);
    const pe = pearson(xs, ys);
    const fit = ols(xs, ys);
    const ci = fisherCI(sp, n);
    const p = correlationPValue(pe, n);

    let line: { x1: number; y1: number; x2: number; y2: number } | null = null;
    if (Number.isFinite(fit.m) && n >= 2) {
      let min = Infinity;
      let max = -Infinity;
      for (const x of xs) {
        if (x < min) min = x;
        if (x > max) max = x;
      }
      line = {
        x1: min,
        y1: fit.m * min + fit.b,
        x2: max,
        y2: fit.m * max + fit.b,
      };
    }

    const lags: LagPoint[] = laggedCrossCorrelation(xs, ys, MAX_LAG);
    let peakLag: number | null = null;
    let peakAbs = -Infinity;
    for (const l of lags) {
      if (l.n >= MIN_LAG_N && Number.isFinite(l.r) && Math.abs(l.r) > peakAbs) {
        peakAbs = Math.abs(l.r);
        peakLag = l.lag;
      }
    }

    return { n, spearman: sp, pearson: pe, fit, ci, p, line, lags, peakLag };
  }, [aligned]);

  return (
    <div className="space-y-4">
      <CausationBanner />

      {/* Metric pickers */}
      <Card>
        <CardContent className="flex flex-col gap-3 p-4 sm:flex-row sm:items-end">
          <MetricPicker
            label="Metric X (predictor)"
            value={xLoinc}
            exclude={yLoinc}
            onChange={setXLoinc}
          />
          <button
            type="button"
            aria-label="Swap X and Y"
            onClick={() => {
              setXLoinc(yLoinc);
              setYLoinc(xLoinc);
            }}
            className="mb-0.5 inline-flex h-9 w-9 shrink-0 items-center justify-center self-center rounded-md border border-input bg-background text-muted-foreground transition-colors hover:text-foreground focus:outline-none focus:ring-2 focus:ring-ring sm:self-end"
          >
            <GitCompareArrows className="size-4" aria-hidden />
          </button>
          <MetricPicker
            label="Metric Y (outcome)"
            value={yLoinc}
            exclude={xLoinc}
            onChange={setYLoinc}
          />
        </CardContent>
      </Card>

      {isError ? (
        <ErrorState onRetry={() => void Promise.all([xQuery.refetch(), yQuery.refetch()])} />
      ) : isLoading ? (
        <LoadingState />
      ) : !aligned || aligned.xs.length === 0 ? (
        <EmptyState />
      ) : (
        <ResultView
          xMeta={xMeta}
          yMeta={yMeta}
          scatter={aligned.scatter}
          analysis={analysis!}
        />
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Result view.
// ---------------------------------------------------------------------------

function ResultView({
  xMeta,
  yMeta,
  scatter,
  analysis,
}: {
  xMeta: MetricOption;
  yMeta: MetricOption;
  scatter: ScatterDatum[];
  analysis: Analysis;
}) {
  const { n, spearman: sp, pearson: pe, fit, ci, p, line, lags, peakLag } =
    analysis;
  const smallN = n < MIN_N;
  const str = strength(Math.abs(sp));
  const direction = sp > 0 ? "positive" : sp < 0 ? "negative" : "flat";
  const significant = Number.isFinite(p) && p < 0.05 && !smallN;

  return (
    <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
      {/* Scatter + regression */}
      <Card className="xl:col-span-2">
        <CardHeader className="flex-row items-center justify-between gap-2 space-y-0">
          <CardTitle className="flex items-center gap-2">
            <Activity className="size-4 text-muted-foreground" aria-hidden />
            {xMeta.display} vs {yMeta.display}
          </CardTitle>
          <StatusBadge
            status={str.level}
            variant="soft"
            label={`${str.label} · ${direction}`}
          />
        </CardHeader>
        <CardContent className="pt-0">
          <ScatterCorrelationChart
            data={scatter}
            xLabel={xMeta.display}
            yLabel={yMeta.display}
            xUnit={xMeta.unit === "{score}" ? "" : xMeta.unit}
            yUnit={yMeta.unit === "{score}" ? "" : yMeta.unit}
            line={line}
          />
          <p className="mt-2 text-xs text-muted-foreground">
            Each point is one calendar day where both metrics were recorded.
            The line is an ordinary-least-squares fit — a descriptive trend, not
            a prediction of one metric from the other.
          </p>
        </CardContent>
      </Card>

      {/* Headline statistics */}
      <Card>
        <CardHeader className="space-y-0 pb-2">
          <CardTitle>Correlation</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          {smallN ? (
            <div className="flex items-start gap-2 rounded-md border border-status-warning/40 bg-status-warning/10 px-3 py-2 text-xs">
              <TriangleAlert
                className="mt-0.5 size-3.5 shrink-0 text-status-warning"
                aria-hidden
              />
              <span>
                Only <span className="font-medium tabular-nums">{n}</span>{" "}
                overlapping days — too few to trust. Coefficients are shown but
                should be treated as noise until you have ≥ {MIN_N}.
              </span>
            </div>
          ) : null}

          <div className="grid grid-cols-2 gap-2">
            <Stat
              label="Spearman ρ"
              emphasis
              value={fmtCoef(sp)}
              sub={smallN ? "unreliable (low n)" : `${str.label} · ${direction}`}
            />
            <Stat label="Pearson r" value={fmtCoef(pe)} sub="linear" />
            <Stat
              label="R²"
              value={fmtCoef(fit.r2)}
              sub={
                Number.isFinite(fit.r2)
                  ? `${Math.round(fit.r2 * 100)}% shared variance`
                  : undefined
              }
            />
            <Stat label="n (days)" value={<span className="tabular-nums">{n}</span>} />
            <Stat
              label="95% CI (ρ)"
              value={
                Number.isFinite(ci.lower)
                  ? `${fmtCoef(ci.lower)} … ${fmtCoef(ci.upper)}`
                  : "—"
              }
              sub="Fisher-z"
            />
            <Stat
              label="Significance"
              value={
                Number.isFinite(p) ? (
                  <span className="tabular-nums">
                    p {p < 0.001 ? "< 0.001" : `= ${p.toFixed(3)}`}
                  </span>
                ) : (
                  "—"
                )
              }
              sub={
                smallN
                  ? "gated (low n)"
                  : significant
                    ? "p < 0.05"
                    : "not significant"
              }
            />
          </div>

          <div className="flex flex-wrap items-center gap-2 pt-1">
            {smallN ? (
              <StatusBadge status="warning" variant="soft" label="Small sample" />
            ) : significant ? (
              <StatusBadge status="normal" variant="soft" label="Statistically significant" />
            ) : (
              <StatusBadge status="info" variant="soft" label="Consistent with noise" />
            )}
          </div>
        </CardContent>
      </Card>

      {/* Lagged cross-correlation */}
      <Card className="xl:col-span-3">
        <CardHeader className="flex-row items-center justify-between gap-2 space-y-0 pb-2">
          <CardTitle>Lagged cross-correlation (±{MAX_LAG}d)</CardTitle>
          {peakLag != null ? (
            <span className="text-xs text-muted-foreground">
              peak at lag{" "}
              <span className="font-medium tabular-nums text-foreground">
                {peakLag > 0 ? `+${peakLag}` : peakLag}d
              </span>
            </span>
          ) : null}
        </CardHeader>
        <CardContent className="pt-0">
          <LagChart data={lags} minN={MIN_LAG_N} peakLag={peakLag} />
          <p className="mt-1 text-xs text-muted-foreground">
            Correlation of {xMeta.display} with {yMeta.display} shifted by each
            lag. A peak at a non-zero lag <em>suggests</em> a lead/lag
            relationship worth investigating — it does not establish that one
            causes the other. Faded bars have too few overlapping days
            (n &lt; {MIN_LAG_N}) to interpret.
          </p>
        </CardContent>
      </Card>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Causation framing (first-class element).
// ---------------------------------------------------------------------------

function CausationBanner() {
  return (
    <div className="flex items-start gap-2.5 rounded-lg border border-status-info/40 bg-status-info/10 px-4 py-3">
      <Info className="mt-0.5 size-4 shrink-0 text-status-info" aria-hidden />
      <div className="text-sm">
        <span className="font-medium">Correlation ≠ causation.</span>{" "}
        <span className="text-muted-foreground">
          This is an exploratory n-of-1 view on your own data. A relationship
          here can be coincidence, driven by a hidden third factor (season,
          training, illness), or reversed. All math runs on your device — no raw
          series leaves the browser. Use it to form questions, not conclusions.
        </span>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Loading / empty / error states.
// ---------------------------------------------------------------------------

function LoadingState() {
  return (
    <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
      <Card className="xl:col-span-2">
        <CardHeader className="pb-2">
          <Skeleton className="h-4 w-48" />
        </CardHeader>
        <CardContent>
          <Skeleton className="h-[340px] w-full" />
        </CardContent>
      </Card>
      <Card>
        <CardHeader className="pb-2">
          <Skeleton className="h-4 w-28" />
        </CardHeader>
        <CardContent className="grid grid-cols-2 gap-2">
          {Array.from({ length: 6 }).map((_, i) => (
            <Skeleton key={i} className="h-16 w-full" />
          ))}
        </CardContent>
      </Card>
      <Card className="xl:col-span-3">
        <CardHeader className="pb-2">
          <Skeleton className="h-4 w-56" />
        </CardHeader>
        <CardContent>
          <Skeleton className="h-[160px] w-full" />
        </CardContent>
      </Card>
    </div>
  );
}

function EmptyState() {
  return (
    <Card>
      <CardContent className="flex flex-col items-center justify-center gap-2 py-16 text-center">
        <GitCompareArrows className="size-8 text-muted-foreground" aria-hidden />
        <div className="text-sm font-medium">No overlapping days</div>
        <p className="max-w-sm text-xs text-muted-foreground">
          The two selected metrics have no calendar days in common, so there is
          nothing to correlate. Pick a different pair of metrics.
        </p>
      </CardContent>
    </Card>
  );
}

function ErrorState({ onRetry }: { onRetry: () => void }) {
  return (
    <Card>
      <CardContent className="flex flex-col items-center justify-center gap-3 py-16 text-center">
        <StatusBadge status="critical" label="Failed to load" />
        <p className="max-w-sm text-xs text-muted-foreground">
          One of the metric timeseries could not be loaded. Check the API
          connection and try again.
        </p>
        <button
          type="button"
          onClick={onRetry}
          className="inline-flex h-8 items-center rounded-md border border-input bg-background px-3 text-sm font-medium transition-colors hover:bg-accent focus:outline-none focus:ring-2 focus:ring-ring"
        >
          Retry
        </button>
      </CardContent>
    </Card>
  );
}
