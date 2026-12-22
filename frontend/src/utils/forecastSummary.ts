import type { ForecastResponse } from '../types/api';
import { formatQuantity } from './numberFormat';

export interface ReviewSeriesItem {
  seriesKey: string;
  productId: string;
  locationId: string;
  reason: string;
  shortReason: string;
  severity: 'high' | 'medium';
  wape: number | null;
}

export interface PlainForecastSummary {
  demand: {
    headline: string;
    detail: string;
    badgeLabel: string;
    badgeVariant: 'info' | 'success' | 'warning' | 'neutral';
  };
  reliability: {
    headline: string;
    detail: string;
    badgeLabel: string;
    badgeVariant: 'success' | 'info' | 'warning' | 'neutral';
  };
  review: {
    headline: string;
    detail: string;
    badgeLabel: string;
    badgeVariant: 'success' | 'warning';
    items: ReviewSeriesItem[];
  };
}

function fmtWhole(value: number): string {
  return formatQuantity(value, 1);
}

export function buildPlainForecastSummary(result: ForecastResponse): PlainForecastSummary {
  const { kpis, horizon, frequency, workbench, comparison, selected_forecasts } = result;
  const seriesCount = kpis.series_count || workbench.length || Object.keys(result.series_selected_models).length;
  const uniqueProducts = new Set(
    workbench.map((r) => String(r['Product ID'] ?? '')).filter(Boolean),
  );
  const productCount = uniqueProducts.size || seriesCount;

  const unitSingular = frequency.toLowerCase() === 'monthly' ? 'month' : 'week';
  const unitPlural = horizon === 1 ? unitSingular : `${unitSingular}s`;
  const safeHorizon = Math.max(1, horizon || 1);
  const perPeriodForecast = kpis.total_forecast_qty / safeHorizon;

  // Compute historical pace over a matching recent window for apples-to-apples comparison
  const histByPeriod = new Map<string, number>();
  for (const row of selected_forecasts) {
    const recType = String(row['Record Type'] ?? '');
    if (recType !== 'Historical' && recType !== 'Actual') continue;
    const period = String(row.Period ?? '');
    const val = Number(row.Actual);
    if (!period || !Number.isFinite(val)) continue;
    histByPeriod.set(period, (histByPeriod.get(period) ?? 0) + val);
  }

  const sortedHistPeriods = Array.from(histByPeriod.entries()).sort((a, b) =>
    a[0].localeCompare(b[0]),
  );
  const recentWindow = sortedHistPeriods.slice(-Math.min(sortedHistPeriods.length, safeHorizon));
  const recentHistPace =
    recentWindow.length > 0
      ? recentWindow.reduce((sum, [, v]) => sum + v, 0) / recentWindow.length
      : null;

  let paceClause = '';
  let demandBadgeLabel = `${fmtWhole(perPeriodForecast)}/${unitSingular}`;
  let demandBadgeVariant: 'info' | 'success' | 'warning' | 'neutral' = 'info';

  if (recentHistPace !== null && recentHistPace > 0) {
    const deltaPct = ((perPeriodForecast - recentHistPace) / recentHistPace) * 100;
    const roundedPct = Math.abs(deltaPct).toFixed(1);
    if (Math.abs(deltaPct) < 2) {
      paceClause = ` Roughly in line with the recent ${recentWindow.length}-${unitSingular} pace (~${fmtWhole(recentHistPace)}/${unitSingular}).`;
      demandBadgeLabel = 'Steady pace';
      demandBadgeVariant = 'neutral';
    } else if (deltaPct > 0) {
      paceClause = ` That is ${roundedPct}% higher than the recent ${recentWindow.length}-${unitSingular} pace (~${fmtWhole(recentHistPace)}/${unitSingular}).`;
      demandBadgeLabel = `+${roundedPct}% vs recent`;
      demandBadgeVariant = 'success';
    } else {
      paceClause = ` That is ${roundedPct}% lower than the recent ${recentWindow.length}-${unitSingular} pace (~${fmtWhole(recentHistPace)}/${unitSingular}).`;
      demandBadgeLabel = `-${roundedPct}% vs recent`;
      demandBadgeVariant = 'warning';
    }
  }

  // Top projected driver series
  let topSeriesKey = '';
  let topSeriesQty = -1;
  for (const row of workbench) {
    const val = Number(row['Selected Forecast']);
    if (Number.isFinite(val) && val > topSeriesQty) {
      topSeriesQty = val;
      topSeriesKey = String(row['Series Key'] ?? '');
    }
  }
  const topDriverClause =
    topSeriesKey && topSeriesQty > 0 && kpis.total_forecast_qty > 0
      ? ` Highest volume: ${topSeriesKey} (${fmtWhole(topSeriesQty)} units, ${Math.round((topSeriesQty / kpis.total_forecast_qty) * 100)}% of total).`
      : '';

  const demandHeadline = `Expected: ${fmtWhole(kpis.total_forecast_qty)} units over ${horizon} ${unitPlural}`;
  const demandDetail = `Averaging ~${fmtWhole(perPeriodForecast)} units/${unitSingular} across ${productCount} product${productCount === 1 ? '' : 's'} (${seriesCount} series).${paceClause}${topDriverClause}`;

  // Reliability summary
  const wape = kpis.backtesting_wape;
  const bias = kpis.forecast_bias;
  let relBadgeLabel = 'Unscored';
  let relBadgeVariant: 'success' | 'info' | 'warning' | 'neutral' = 'neutral';
  let relHeadline = 'Reliability could not be scored';
  let relDetail =
    'Too few historical periods were available to run backtesting validation. Treat numbers as directional estimates.';

  if (wape !== null && Number.isFinite(wape)) {
    const accuracyPct = Math.max(0, Math.min(100, 100 - wape));
    let tierText = '';
    if (wape < 10) {
      relBadgeLabel = 'High reliability';
      relBadgeVariant = 'success';
      relHeadline = `High accuracy (~${accuracyPct.toFixed(1)}% on backtests)`;
      tierText = `Historical validation shows only ${wape.toFixed(1)}% average error (WAPE).`;
    } else if (wape <= 25) {
      relBadgeLabel = 'Moderate reliability';
      relBadgeVariant = 'info';
      relHeadline = `Moderate accuracy (~${accuracyPct.toFixed(1)}% on backtests)`;
      tierText = `Historical validation shows ${wape.toFixed(1)}% average error (WAPE), suitable for standard planning.`;
    } else {
      relBadgeLabel = 'Low reliability';
      relBadgeVariant = 'warning';
      relHeadline = `Higher uncertainty (${wape.toFixed(1)}% avg error)`;
      tierText = `Demand has been volatile on historical backtests (${wape.toFixed(1)}% WAPE) — plan with safety buffer.`;
    }

    let biasText = '';
    if (bias !== null && Number.isFinite(bias)) {
      if (Math.abs(bias) < 3) {
        biasText = ' Estimates are balanced with minimal systematic bias.';
      } else if (bias >= 3) {
        biasText = ` Forecasts tend to run slightly high (+${bias.toFixed(1)}% bias).`;
      } else {
        biasText = ` Forecasts tend to run slightly low (${bias.toFixed(1)}% bias).`;
      }
    }

    const modelText =
      kpis.best_fit_model && kpis.best_fit_model !== 'No Eligible Best Fit'
        ? ` Most series were best fit by ${kpis.best_fit_model}.`
        : '';

    relDetail = `${tierText}${biasText}${modelText}`;
  }

  // Products / series needing review
  const activeCompBySeries = new Map<string, Record<string, any>>();
  for (const row of comparison) {
    const sKey = String(row['Series Key'] ?? '');
    if (!sKey) continue;
    const isSelected = Boolean(row['Is Selected']);
    const selModel = result.series_selected_models[sKey];
    if (isSelected || (selModel && row['Model Name'] === selModel)) {
      activeCompBySeries.set(sKey, row);
    }
  }

  const seriesMeta = new Map<string, { prod: string; loc: string }>();
  for (const row of workbench) {
    const sKey = String(row['Series Key'] ?? '');
    if (sKey) {
      seriesMeta.set(sKey, {
        prod: String(row['Product ID'] ?? sKey),
        loc: String(row['Location ID'] ?? ''),
      });
    }
  }

  const reviewItems: ReviewSeriesItem[] = [];
  let overrideCount = 0;

  for (const sKey of Object.keys(result.series_selected_models)) {
    const meta = seriesMeta.get(sKey) ?? { prod: sKey, loc: '' };
    const elig = result.series_eligibility_status[sKey] || '';
    const comp = activeCompBySeries.get(sKey);
    const sWape = comp && comp.WAPE != null ? Number(comp.WAPE) : null;
    const sBias = comp && comp['Forecast Bias'] != null ? Number(comp['Forecast Bias']) : null;

    if (result.series_selected_models[sKey] !== result.series_best_models[sKey]) {
      overrideCount += 1;
    }

    if (elig && !elig.startsWith('Eligible')) {
      reviewItems.push({
        seriesKey: sKey,
        productId: meta.prod,
        locationId: meta.loc,
        reason: 'Insufficient history or failed validation',
        shortReason: 'No valid fit',
        severity: 'high',
        wape: sWape,
      });
    } else if (sWape !== null && Number.isFinite(sWape) && sWape >= 25) {
      reviewItems.push({
        seriesKey: sKey,
        productId: meta.prod,
        locationId: meta.loc,
        reason: `High backtest error (${sWape.toFixed(1)}% WAPE)`,
        shortReason: `${sWape.toFixed(1)}% WAPE`,
        severity: 'medium',
        wape: sWape,
      });
    } else if (sBias !== null && Number.isFinite(sBias) && Math.abs(sBias) >= 15) {
      reviewItems.push({
        seriesKey: sKey,
        productId: meta.prod,
        locationId: meta.loc,
        reason: `${sBias > 0 ? 'Over' : 'Under'}-forecast bias (${sBias > 0 ? '+' : ''}${sBias.toFixed(1)}%)`,
        shortReason: `${sBias > 0 ? '+' : ''}${sBias.toFixed(1)}% bias`,
        severity: 'medium',
        wape: sWape,
      });
    }
  }

  reviewItems.sort((a, b) => {
    if (a.severity !== b.severity) return a.severity === 'high' ? -1 : 1;
    return (b.wape ?? -1) - (a.wape ?? -1);
  });

  const flaggedProducts = Array.from(new Set(reviewItems.map((item) => item.productId)));
  const overrideNote =
    kpis.override_count > 0 || overrideCount > 0
      ? ` ${Math.max(kpis.override_count, overrideCount)} manual override${Math.max(kpis.override_count, overrideCount) === 1 ? ' is' : 's are'} active.`
      : '';

  let reviewHeadline = 'No products flagged for review';
  let reviewDetail = `All ${seriesCount} series passed validation with backtesting error below 25%.${overrideNote}`;
  let reviewBadgeLabel = 'All clear';
  let reviewBadgeVariant: 'success' | 'warning' = 'success';

  if (reviewItems.length > 0) {
    reviewBadgeLabel = `${reviewItems.length} series flagged`;
    reviewBadgeVariant = 'warning';
    const prodListPreview = flaggedProducts.slice(0, 3).join(', ');
    const moreProds =
      flaggedProducts.length > 3 ? `, and ${flaggedProducts.length - 3} more` : '';
    reviewHeadline = `${flaggedProducts.length} product${flaggedProducts.length === 1 ? '' : 's'} need${flaggedProducts.length === 1 ? 's' : ''} review (${reviewItems.length} series)`;
    reviewDetail = `Check ${prodListPreview}${moreProds} due to higher error, bias, or limited history. Select a chip below to inspect.${overrideNote}`;
  }

  return {
    demand: {
      headline: demandHeadline,
      detail: demandDetail,
      badgeLabel: demandBadgeLabel,
      badgeVariant: demandBadgeVariant,
    },
    reliability: {
      headline: relHeadline,
      detail: relDetail,
      badgeLabel: relBadgeLabel,
      badgeVariant: relBadgeVariant,
    },
    review: {
      headline: reviewHeadline,
      detail: reviewDetail,
      badgeLabel: reviewBadgeLabel,
      badgeVariant: reviewBadgeVariant,
      items: reviewItems,
    },
  };
}
