const NUMBER_LOCALE = 'en-US';

function toFiniteNumber(val: unknown): number | null {
  if (val === null || val === undefined || val === '') return null;
  const num = typeof val === 'number' ? val : Number(val);
  return Number.isFinite(num) ? num : null;
}

/**
 * Format integer counts (records, SKUs, locations, series) with grouping separators.
 */
export function formatCount(val: unknown): string {
  const num = toFiniteNumber(val);
  if (num === null) return '—';
  return Math.round(num).toLocaleString(NUMBER_LOCALE, {
    maximumFractionDigits: 0,
  });
}

/**
 * Single number-format convention for quantities & metrics across cards and tables.
 */
export function formatQuantity(val: unknown, maxDecimals = 1): string {
  const num = toFiniteNumber(val);
  if (num === null) return '—';
  return num.toLocaleString(NUMBER_LOCALE, {
    minimumFractionDigits: 0,
    maximumFractionDigits: maxDecimals,
  });
}

/**
 * Consistent percentage formatting across cards and tables.
 */
export function formatPercent(val: unknown, signed = false, maxDecimals = 1): string {
  const num = toFiniteNumber(val);
  if (num === null) return '—';
  const sign = signed && num > 0 ? '+' : '';
  return `${sign}${num.toLocaleString(NUMBER_LOCALE, {
    minimumFractionDigits: 0,
    maximumFractionDigits: maxDecimals,
  })}%`;
}

/**
 * Compact suffix format for chart tooltips (e.g. 21.5K, 1.2M).
 */
export function formatCompactNumber(val: unknown): string {
  const num = toFiniteNumber(val);
  if (num === null) return '—';
  const abs = Math.abs(num);
  if (abs >= 1_000_000_000) {
    return `${(num / 1_000_000_000).toFixed(1).replace(/\.0$/, '')}B`;
  }
  if (abs >= 1_000_000) {
    return `${(num / 1_000_000).toFixed(1).replace(/\.0$/, '')}M`;
  }
  if (abs >= 1_000) {
    return `${(num / 1_000).toFixed(1).replace(/\.0$/, '')}K`;
  }
  return formatQuantity(num, 1);
}

/**
 * Numeric export representation matching display precision without quotes or commas.
 */
export function toExportNumericValue(val: unknown, maxDecimals = 1): string {
  const num = toFiniteNumber(val);
  if (num === null) return '';
  const factor = 10 ** maxDecimals;
  const rounded = Math.round(num * factor) / factor;
  return String(Object.is(rounded, -0) ? 0 : rounded);
}
