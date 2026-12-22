export interface ForecastrThemeTokens {
  bgPage: string;
  bgSurface: string;
  bgSidebar: string;
  bgSelected: string;
  border: string;
  borderStrong: string;
  textPrimary: string;
  textSecondary: string;
  textMuted: string;
  accent: string;
  success: string;
  warning: string;
  error: string;
  chartActual: string;
  chartForecast: string;
  chartOther: string;
  chartOtherAlt: string;
  chartBand: string;
  chartGrid: string;
}

const CSS_TOKEN_KEYS: Record<keyof ForecastrThemeTokens, string> = {
  bgPage: '--fc-bg-page',
  bgSurface: '--fc-bg-surface',
  bgSidebar: '--fc-bg-sidebar',
  bgSelected: '--fc-bg-selected',
  border: '--fc-border',
  borderStrong: '--fc-border-strong',
  textPrimary: '--fc-text-primary',
  textSecondary: '--fc-text-secondary',
  textMuted: '--fc-text-muted',
  accent: '--fc-accent',
  success: '--fc-success',
  warning: '--fc-warning',
  error: '--fc-error',
  chartActual: '--fc-chart-actual',
  chartForecast: '--fc-chart-forecast',
  chartOther: '--fc-chart-other',
  chartOtherAlt: '--fc-chart-other-alt',
  chartBand: '--fc-chart-band',
  chartGrid: '--fc-chart-grid',
};

/**
 * Read active CSS theme variables once for programmatic consumers such as Plotly.
 */
export function getThemeTokens(): ForecastrThemeTokens {
  const styles =
    typeof window !== 'undefined' && typeof document !== 'undefined'
      ? window.getComputedStyle(document.documentElement)
      : null;

  const out = {} as ForecastrThemeTokens;
  for (const key of Object.keys(CSS_TOKEN_KEYS) as Array<keyof ForecastrThemeTokens>) {
    const val = styles?.getPropertyValue(CSS_TOKEN_KEYS[key]).trim() ?? '';
    out[key] = val;
  }
  return out;
}
