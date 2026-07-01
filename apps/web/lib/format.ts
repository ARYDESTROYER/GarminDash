/** Number / date / unit formatting helpers shared across pages. */

const numberFmt = new Intl.NumberFormat("en-US", {
  maximumFractionDigits: 2,
});

const compactFmt = new Intl.NumberFormat("en-US", {
  notation: "compact",
  maximumFractionDigits: 1,
});

/** Format a numeric value, tolerating null/undefined. */
export function formatNumber(
  value: number | null | undefined,
  fractionDigits?: number,
): string {
  if (value == null || Number.isNaN(value)) return "—";
  if (fractionDigits != null) {
    return value.toFixed(fractionDigits);
  }
  return numberFmt.format(value);
}

/** Compact number formatting (e.g. 12.3k) for dense KPI cards. */
export function formatCompact(value: number | null | undefined): string {
  if (value == null || Number.isNaN(value)) return "—";
  return compactFmt.format(value);
}

/** Format a value with its unit; renders "—" when no value. */
export function formatValueUnit(
  value: number | null | undefined,
  unit: string | null | undefined,
  fractionDigits?: number,
): string {
  if (value == null || Number.isNaN(value)) return "—";
  const num = formatNumber(value, fractionDigits);
  if (!unit || unit === "1" || unit === "{score}") return num;
  if (unit === "%") return `${num}%`;
  return `${num} ${unit}`;
}

/** Signed delta with an arrow glyph, for 7-day change chips. */
export function formatDelta(
  delta: number | null | undefined,
  fractionDigits = 1,
): string {
  if (delta == null || Number.isNaN(delta)) return "—";
  const arrow = delta > 0 ? "▲" : delta < 0 ? "▼" : "→";
  return `${arrow} ${Math.abs(delta).toFixed(fractionDigits)}`;
}

const dateFmt = new Intl.DateTimeFormat("en-US", {
  month: "short",
  day: "numeric",
  year: "numeric",
});

const dateTimeFmt = new Intl.DateTimeFormat("en-US", {
  month: "short",
  day: "numeric",
  hour: "numeric",
  minute: "2-digit",
});

/** Parse a value into a Date, tolerating strings, epoch ms, and Date. */
function toDate(value: string | number | Date): Date {
  return value instanceof Date ? value : new Date(value);
}

/** Format an absolute calendar date (e.g. "Jul 2, 2026"). */
export function formatDate(value: string | number | Date): string {
  const d = toDate(value);
  if (Number.isNaN(d.getTime())) return "—";
  return dateFmt.format(d);
}

/** Format a date + time (e.g. "Jul 2, 3:04 PM"). */
export function formatDateTime(value: string | number | Date): string {
  const d = toDate(value);
  if (Number.isNaN(d.getTime())) return "—";
  return dateTimeFmt.format(d);
}

const RELATIVE_UNITS: Array<[Intl.RelativeTimeFormatUnit, number]> = [
  ["year", 60 * 60 * 24 * 365],
  ["month", 60 * 60 * 24 * 30],
  ["day", 60 * 60 * 24],
  ["hour", 60 * 60],
  ["minute", 60],
  ["second", 1],
];

const relFmt = new Intl.RelativeTimeFormat("en-US", { numeric: "auto" });

/** "3 hours ago" style relative time from now. */
export function formatRelative(value: string | number | Date): string {
  const d = toDate(value);
  if (Number.isNaN(d.getTime())) return "—";
  const deltaSec = (d.getTime() - Date.now()) / 1000;
  for (const [unit, secondsInUnit] of RELATIVE_UNITS) {
    if (Math.abs(deltaSec) >= secondsInUnit || unit === "second") {
      return relFmt.format(Math.round(deltaSec / secondsInUnit), unit);
    }
  }
  return "just now";
}

/** Format seconds as H:MM (for sleep durations stored in seconds). */
export function formatDuration(seconds: number | null | undefined): string {
  if (seconds == null || Number.isNaN(seconds)) return "—";
  const totalMinutes = Math.round(seconds / 60);
  const h = Math.floor(totalMinutes / 60);
  const m = totalMinutes % 60;
  return `${h}h ${m.toString().padStart(2, "0")}m`;
}
