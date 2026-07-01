/**
 * Client-side LTTB downsampling + per-bucket min/max envelope, kept local to the
 * Trends feature (lib/* is owned by the scaffold and must not be edited).
 *
 * LTTB (Largest-Triangle-Three-Buckets) preserves the visual shape of a dense
 * series with far fewer points, but it can drop transient spikes — so we pair it
 * with a min/max envelope computed over the SAME buckets. Both operate on the
 * columnar [xSeconds[], y[]] shape that UplotChart consumes.
 */

export interface ColumnarSeries {
  /** UNIX epoch seconds, ascending. */
  x: number[];
  /** Values aligned to x. */
  y: number[];
}

/** A downsampled series plus a per-x min/max envelope aligned to the output x. */
export interface DownsampledSeries extends ColumnarSeries {
  envMin: number[];
  envMax: number[];
}

/**
 * Largest-Triangle-Three-Buckets downsample to at most `threshold` points.
 * Returns the original series unchanged when it already fits. The envelope is
 * built from the raw points that fall into each LTTB bucket so spikes survive.
 */
export function lttb(
  x: number[],
  y: number[],
  threshold: number,
): DownsampledSeries {
  const n = x.length;
  if (threshold >= n || threshold <= 2 || n === 0) {
    // No reduction: envelope equals the value itself.
    return { x: [...x], y: [...y], envMin: [...y], envMax: [...y] };
  }

  const sampledX: number[] = [];
  const sampledY: number[] = [];
  const envMin: number[] = [];
  const envMax: number[] = [];

  // Bucket size for the "middle" points (first & last kept verbatim).
  const bucketSize = (n - 2) / (threshold - 2);

  // Always keep the first point.
  sampledX.push(x[0]!);
  sampledY.push(y[0]!);
  envMin.push(y[0]!);
  envMax.push(y[0]!);

  let a = 0; // index of the previously selected point

  for (let i = 0; i < threshold - 2; i++) {
    const rangeStart = Math.floor((i + 1) * bucketSize) + 1;
    let rangeEnd = Math.floor((i + 2) * bucketSize) + 1;
    rangeEnd = rangeEnd < n ? rangeEnd : n;

    // Average of the NEXT bucket (the third triangle vertex).
    const avgRangeStart = Math.floor((i + 1) * bucketSize) + 1;
    let avgRangeEnd = Math.floor((i + 2) * bucketSize) + 1;
    avgRangeEnd = avgRangeEnd < n ? avgRangeEnd : n;
    let avgX = 0;
    let avgY = 0;
    const avgCount = avgRangeEnd - avgRangeStart || 1;
    for (let j = avgRangeStart; j < avgRangeEnd; j++) {
      avgX += x[j]!;
      avgY += y[j]!;
    }
    avgX /= avgCount;
    avgY /= avgCount;

    // Point A (the last selected point).
    const pointAX = x[a]!;
    const pointAY = y[a]!;

    let maxArea = -1;
    let nextA = rangeStart;
    let selectedX = x[rangeStart]!;
    let selectedY = y[rangeStart]!;

    // Track raw min/max across this bucket for the envelope.
    let bucketMin = Infinity;
    let bucketMax = -Infinity;

    for (let j = rangeStart; j < rangeEnd; j++) {
      const py = y[j]!;
      if (py < bucketMin) bucketMin = py;
      if (py > bucketMax) bucketMax = py;

      const area =
        Math.abs(
          (pointAX - avgX) * (py - pointAY) -
            (pointAX - x[j]!) * (avgY - pointAY),
        ) * 0.5;
      if (area > maxArea) {
        maxArea = area;
        nextA = j;
        selectedX = x[j]!;
        selectedY = py;
      }
    }

    sampledX.push(selectedX);
    sampledY.push(selectedY);
    envMin.push(Number.isFinite(bucketMin) ? bucketMin : selectedY);
    envMax.push(Number.isFinite(bucketMax) ? bucketMax : selectedY);
    a = nextA;
  }

  // Always keep the last point.
  sampledX.push(x[n - 1]!);
  sampledY.push(y[n - 1]!);
  envMin.push(y[n - 1]!);
  envMax.push(y[n - 1]!);

  return { x: sampledX, y: sampledY, envMin, envMax };
}

/** Binary-search the first index in ascending `xs` with xs[i] >= target. */
function lowerBound(xs: number[], target: number): number {
  let lo = 0;
  let hi = xs.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (xs[mid]! < target) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}

/** Inclusive slice of a columnar series to [startSec, endSec]. */
export function sliceRange(
  x: number[],
  y: number[],
  startSec: number,
  endSec: number,
): ColumnarSeries {
  const lo = lowerBound(x, startSec);
  let hi = lowerBound(x, endSec);
  // Include the point exactly at endSec if present.
  if (hi < x.length && x[hi] === endSec) hi += 1;
  return { x: x.slice(lo, hi), y: y.slice(lo, hi) };
}
