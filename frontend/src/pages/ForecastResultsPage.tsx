import { useEffect, useMemo, useState } from 'react';
import { Badge } from '@astryxdesign/core/Badge';
import { Banner } from '@astryxdesign/core/Banner';
import { Button } from '@astryxdesign/core/Button';
import { Card } from '@astryxdesign/core/Card';
import { Divider } from '@astryxdesign/core/Divider';
import { EmptyState } from '@astryxdesign/core/EmptyState';
import { Grid } from '@astryxdesign/core/Grid';
import { Heading } from '@astryxdesign/core/Heading';
import { HStack } from '@astryxdesign/core/HStack';
import { Selector } from '@astryxdesign/core/Selector';
import { Table } from '@astryxdesign/core/Table';
import { Tab, TabList } from '@astryxdesign/core/TabList';
import { Text } from '@astryxdesign/core/Text';
import { TextInput } from '@astryxdesign/core/TextInput';
import { VStack } from '@astryxdesign/core/VStack';
import { ArrowLeft, Check, Download } from 'lucide-react';
import type { Data, Layout } from 'plotly.js';
import { downloadForecastWorkbook, overrideForecastModelApi } from '../api/client';
import { KpiCard } from '../components/KpiCard';
import { ModelComparisonCard } from '../components/ModelComparisonCard';
import { PeriodBreakdownCard } from '../components/PeriodBreakdownCard';
import { PlotlyChart } from '../components/PlotlyChart';
import { getThemeTokens } from '../styles/themeTokens';
import type { ForecastResponse } from '../types/api';
import { buildPlainForecastSummary } from '../utils/forecastSummary';
import { formatPercent, formatQuantity } from '../utils/numberFormat';

interface ForecastResultsPageProps {
  sessionId: string | null;
  forecastResult: ForecastResponse | null;
  onForecastUpdated: (res: ForecastResponse) => void;
  onBackToConfig: () => void;
}

const fmtMetric = (v: number | null | undefined, suffix = ''): string => {
  if (suffix === '%') return formatPercent(v, false, 1);
  return formatQuantity(v, 1);
};

const MODEL_AXIS_LABELS: Record<string, string> = {
  'Naive Forecast': 'Naive<br>Forecast',
  'Seasonal Naive Forecast': 'Seasonal<br>Naive',
  'Simple Moving Average': 'Simple<br>Moving Avg',
  'Weighted Moving Average': 'Weighted<br>Moving Avg',
  'Simple Exponential Smoothing': 'Simple Exp.<br>Smoothing',
  "Holt's Linear Trend": "Holt's Linear<br>Trend",
  'Holt-Winters Exponential Smoothing': 'Holt-Winters<br>Smoothing',
  'Linear Regression': 'Linear<br>Regression',
  "Croston's Method": "Croston's<br>Method",
};

const COMPACT_HORIZONTAL_LABELS: Record<string, string> = {
  'Simple Exponential Smoothing': 'Simple Exp. Smoothing',
  'Holt-Winters Exponential Smoothing': 'Holt-Winters Smoothing',
  'Weighted Moving Average': 'Weighted Moving Avg',
};

const formatModelAxisLabel = (name: string): string => {
  if (MODEL_AXIS_LABELS[name]) return MODEL_AXIS_LABELS[name];
  const words = name.trim().split(/\s+/);
  if (words.length <= 1) return name;
  const mid = Math.ceil(words.length / 2);
  return `${words.slice(0, mid).join(' ')}<br>${words.slice(mid).join(' ')}`;
};

export function ForecastResultsPage({
  sessionId,
  forecastResult,
  onForecastUpdated,
  onBackToConfig,
}: ForecastResultsPageProps) {
  const [selectedSeries, setSelectedSeries] = useState<string>('');
  const [activeTab, setActiveTab] = useState<string>('charts');
  const [overrideModel, setOverrideModel] = useState<string>('');
  const [overrideReason, setOverrideReason] = useState<string>('');
  const [isUpdatingOverride, setIsUpdatingOverride] = useState(false);
  const [isExporting, setIsExporting] = useState(false);
  const [statusBanner, setStatusBanner] = useState<{ status: 'success' | 'error'; text: string } | null>(
    null,
  );

  const seriesKeys = useMemo(() => {
    if (!forecastResult) return [];
    return Object.keys(forecastResult.series_selected_models);
  }, [forecastResult]);

  useEffect(() => {
    if (seriesKeys.length > 0 && !seriesKeys.includes(selectedSeries)) {
      setSelectedSeries(seriesKeys[0]);
    }
  }, [seriesKeys, selectedSeries]);

  const seriesComparisonRows = useMemo((): Array<Record<string, any>> => {
    if (!forecastResult || !selectedSeries) return [];
    return forecastResult.comparison
      .filter((r) => r['Series Key'] === selectedSeries)
      .map((r, i) => ({ ...r, __id: `${r['Series Key']}-${r['Model Name']}-${i}` }));
  }, [forecastResult, selectedSeries]);

  const validModelsForSeries = useMemo(() => {
    return seriesComparisonRows
      .filter((r) => r['Model Status'] === 'Valid')
      .map((r) => String(r['Model Name']));
  }, [seriesComparisonRows]);

  useEffect(() => {
    if (!forecastResult || !selectedSeries) return;
    const current = forecastResult.series_selected_models[selectedSeries];
    if (current && validModelsForSeries.includes(current)) {
      setOverrideModel(current);
    } else if (validModelsForSeries.length > 0) {
      setOverrideModel(validModelsForSeries[0]);
    } else {
      setOverrideModel('');
    }
  }, [selectedSeries, forecastResult, validModelsForSeries]);

  // Chart A: Historical Actual vs Best Fit / Selected Forecast + CI
  const actualVsForecastSpec = useMemo(() => {
    if (!forecastResult || !selectedSeries) return null;
    const theme = getThemeTokens();
    const rows = forecastResult.selected_forecasts.filter(
      (r) => r['Series Key'] === selectedSeries,
    );
    const actualRows = rows.filter(
      (r) => r['Record Type'] === 'Historical' || r['Record Type'] === 'Actual',
    );
    const fcRows = rows.filter((r) => r['Record Type'] === 'Forecast');

    const hasBounds = fcRows.some((r) => r['Lower Bound'] != null && r['Upper Bound'] != null);
    const lastActual = actualRows.length > 0 ? actualRows[actualRows.length - 1] : null;
    const firstFc = fcRows.length > 0 ? fcRows[0] : null;

    const traces: Data[] = [
      {
        type: 'scatter',
        mode: 'lines+markers',
        name: 'Historical Actual',
        x: actualRows.map((r) => r.Period),
        y: actualRows.map((r) => r.Actual),
        customdata: actualRows.map((r) => formatQuantity(r.Actual, 1)),
        line: { color: theme.chartActual, width: 2.5 },
        marker: { color: theme.chartActual, size: 6, symbol: 'circle' },
        hovertemplate:
          `<b style="color:${theme.textPrimary}">%{customdata}</b> <span style="color:${theme.textSecondary}">units</span><extra>Historical Actual</extra>`,
      },
    ];

    if (hasBounds) {
      const boundX =
        lastActual && firstFc
          ? [lastActual.Period, ...fcRows.map((r) => r.Period)]
          : fcRows.map((r) => r.Period);
      const upperY =
        lastActual && firstFc
          ? [lastActual.Actual, ...fcRows.map((r) => r['Upper Bound'])]
          : fcRows.map((r) => r['Upper Bound']);
      const lowerY =
        lastActual && firstFc
          ? [lastActual.Actual, ...fcRows.map((r) => r['Lower Bound'])]
          : fcRows.map((r) => r['Lower Bound']);

      traces.push(
        {
          type: 'scatter',
          mode: 'lines',
          name: 'Lower Bound',
          x: boundX,
          y: lowerY,
          line: { width: 0, color: 'transparent' },
          showlegend: false,
          hoverinfo: 'skip',
        },
        {
          type: 'scatter',
          mode: 'lines',
          name: 'Confidence Band',
          x: boundX,
          y: upperY,
          fill: 'tonexty',
          fillcolor: theme.chartBand,
          line: { width: 0, color: 'transparent' },
          hoverinfo: 'skip',
        },
      );
    }

    if (lastActual && firstFc) {
      traces.push({
        type: 'scatter',
        mode: 'lines',
        name: 'Transition',
        x: [lastActual.Period, firstFc.Period],
        y: [lastActual.Actual, firstFc.Forecast],
        line: {
          color: theme.chartForecast,
          width: 2.4,
          dash: '4px,3px' as unknown as 'dash',
        },
        showlegend: false,
        hoverinfo: 'skip',
      });
    }

    const selectedModelLabel = forecastResult.series_selected_models[selectedSeries] || '';
    const fcCustomData = fcRows.map((r) => {
      const valStr = formatQuantity(r.Forecast, 1);
      const ciStr =
        r['Lower Bound'] != null && r['Upper Bound'] != null
          ? ` · 95% CI: ${formatQuantity(r['Lower Bound'], 1)} – ${formatQuantity(
              r['Upper Bound'],
              1,
            )}`
          : '';
      return [valStr, ciStr];
    });

    traces.push({
      type: 'scatter',
      mode: 'lines+markers',
      name: `Selected Forecast (${selectedModelLabel})`,
      x: fcRows.map((r) => r.Period),
      y: fcRows.map((r) => r.Forecast),
      customdata: fcCustomData,
      line: {
        color: theme.chartForecast,
        width: 2.4,
        dash: '4px,3px' as unknown as 'dash',
      },
      marker: {
        color: theme.chartForecast,
        size: 6.5,
        symbol: 'circle',
        line: { color: theme.bgSurface, width: 1 },
      },
      hovertemplate: `<b style="color:${theme.chartForecast}">%{customdata[0]}</b> <span style="color:${theme.textSecondary}">units%{customdata[1]}</span><extra>Selected Forecast (${selectedModelLabel})</extra>`,
    });

    const firstFcPeriod = firstFc?.Period;
    const anchorLabelLeft =
      actualRows.length > 0 && fcRows.length <= Math.max(4, Math.floor(actualRows.length * 0.25));

    const layout: Partial<Layout> = {
      title: {
        text: `Actual vs forecast · ${selectedSeries}`,
      },
      xaxis: { title: { text: 'Period' } },
      yaxis: { title: { text: 'Quantity' } },
      hovermode: 'x unified',
      shapes: firstFcPeriod
        ? [
            {
              type: 'line',
              xref: 'x',
              yref: 'paper',
              x0: firstFcPeriod,
              x1: firstFcPeriod,
              y0: 0,
              y1: 1,
              line: { color: theme.borderStrong, width: 1.5, dash: 'dot' },
              layer: 'below',
            },
          ]
        : undefined,
      annotations: firstFcPeriod
        ? [
            {
              x: firstFcPeriod,
              y: 1.0,
              xref: 'x',
              yref: 'paper',
              text: 'Forecast starts',
              showarrow: false,
              xanchor: anchorLabelLeft ? 'right' : 'left',
              yanchor: 'top',
              xshift: anchorLabelLeft ? -6 : 6,
              yshift: -4,
              font: { size: 11, color: theme.textSecondary },
              bgcolor: theme.bgSurface,
              bordercolor: theme.border,
              borderwidth: 1,
              borderpad: 4,
            },
          ]
        : undefined,
    };

    return { traces, layout };
  }, [forecastResult, selectedSeries]);

  // Chart B: Multi-model Future Forecast Trend (selected in accent, others in calm grey)
  const multiModelTrendSpec = useMemo(() => {
    if (!forecastResult || !selectedSeries) return null;
    const theme = getThemeTokens();
    const rows = forecastResult.all_forecasts.filter((r) => r['Series Key'] === selectedSeries);
    const byModel = new Map<string, Array<Record<string, any>>>();
    for (const r of rows) {
      const m = String(r['Model Name']);
      if (!byModel.has(m)) byModel.set(m, []);
      byModel.get(m)!.push(r);
    }

    const selectedModel = forecastResult.series_selected_models[selectedSeries] || '';
    const wapeByModel = new Map<string, number>();
    for (const r of seriesComparisonRows) {
      const name = String(r['Model Name'] ?? '');
      if (r['Model Status'] === 'Valid' && r.WAPE != null) {
        wapeByModel.set(name, Number(r.WAPE));
      }
    }

    const sortedModels = Array.from(byModel.keys()).sort((a, b) => {
      if (a === selectedModel) return -1;
      if (b === selectedModel) return 1;
      const wa = wapeByModel.has(a) ? wapeByModel.get(a)! : Number.POSITIVE_INFINITY;
      const wb = wapeByModel.has(b) ? wapeByModel.get(b)! : Number.POSITIVE_INFINITY;
      if (wa !== wb) return wa - wb;
      return a.localeCompare(b);
    });

    const visibleDefaults = new Set<string>();
    if (selectedModel && byModel.has(selectedModel)) {
      visibleDefaults.add(selectedModel);
    }
    for (const m of sortedModels) {
      if (visibleDefaults.size >= 3) break;
      visibleDefaults.add(m);
    }

    const comparisonPalette = [
      '#2563EB',
      '#0D9488',
      '#D97706',
      '#7C3AED',
      '#059669',
      '#0284C7',
      '#9333EA',
      '#475569',
    ];
    const comparisonDashes: Array<'solid' | 'dash' | 'dot' | 'dashdot'> = [
      'solid',
      'dash',
      'dot',
      'dashdot',
    ];
    let otherIdx = 0;

    const traces: Data[] = sortedModels.map((modelName) => {
      const mRows = byModel.get(modelName)!;
      const isSelected = modelName === selectedModel;
      const color = isSelected
        ? theme.chartForecast
        : comparisonPalette[otherIdx % comparisonPalette.length];
      const dash = isSelected ? 'solid' : comparisonDashes[otherIdx % comparisonDashes.length];
      if (!isSelected) otherIdx += 1;

      return {
        type: 'scatter',
        mode: 'lines+markers',
        name: modelName,
        x: mRows.map((r) => r.Period),
        y: mRows.map((r) => r.Forecast),
        visible: visibleDefaults.has(modelName) ? true : 'legendonly',
        line: { color, width: isSelected ? 2.8 : 1.8, dash },
        marker: { size: isSelected ? 6 : 4.5, color },
        hovertemplate:
          `<b style="color:${theme.textPrimary}">%{fullData.name}</b><br><span style="color:${theme.textSecondary}">Period:</span> %{x}<br><span style="color:${theme.textSecondary}">Forecast:</span> <b style="color:${theme.textPrimary}">%{y:,.1f}</b> <span style="color:${theme.textSecondary}">units</span><extra></extra>`,
      };
    });

    const layout: Partial<Layout> = {
      title: {
        text: `Model comparison · ${selectedSeries}`,
      },
      xaxis: { title: { text: 'Future Period' } },
      yaxis: { title: { text: 'Forecast Quantity' } },
      margin: { t: 94 },
    };
    return { traces, layout };
  }, [forecastResult, selectedSeries, seriesComparisonRows]);

  // Chart C: Model-wise Backtesting Accuracy (WAPE) — sorted horizontal bars, selected highlighted
  const modelAccuracySpec = useMemo(() => {
    const theme = getThemeTokens();
    const validAsc = seriesComparisonRows
      .filter((r) => r['Model Status'] === 'Valid' && r.WAPE != null)
      .sort((a, b) => Number(a.WAPE) - Number(b.WAPE));
    // Horizontal bars render bottom-to-top in Plotly, so reverse to place best (lowest WAPE) at top
    const validDesc = [...validAsc].reverse();
    const activeModel =
      forecastResult?.series_selected_models[selectedSeries] ||
      forecastResult?.series_best_models[selectedSeries] ||
      '';
    const yModels = validDesc.map((r) => String(r['Model Name']));
    const yTickLabels = yModels.map((m) => COMPACT_HORIZONTAL_LABELS[m] || m);
    const wapeVals = validDesc.map((r) => Number(r.WAPE));
    const maxWape = wapeVals.reduce((acc, v) => Math.max(acc, v), 0);

    const traces: Data[] = [
      {
        type: 'bar',
        orientation: 'h',
        x: wapeVals,
        y: yModels,
        text: wapeVals.map((v) => formatPercent(v, false, 1)),
        textposition: 'outside',
        textfont: { size: 12, color: theme.textPrimary },
        cliponaxis: false,
        marker: {
          color: validDesc.map((r) =>
            r['Model Name'] === activeModel ? theme.chartForecast : theme.chartOtherAlt,
          ),
        },
        hovertemplate:
          `<b style="color:${theme.textPrimary}">%{y}</b><br><span style="color:${theme.textSecondary}">Backtesting WAPE:</span> <b style="color:${theme.textPrimary}">%{x:.1f}%</b><extra></extra>`,
      },
    ];
    const layout: Partial<Layout> = {
      title: { text: 'WAPE % by model' },
      xaxis: {
        title: { text: 'WAPE % (lower is better)' },
        rangemode: 'tozero',
        range: [0, maxWape > 0 ? maxWape * 1.18 : 10],
      },
      yaxis: {
        type: 'category',
        tickmode: 'array',
        tickvals: yModels,
        ticktext: yTickLabels,
        automargin: true,
      },
      margin: { l: 155, r: 44, b: 40 },
    };
    return { traces, layout, barCount: validDesc.length };
  }, [seriesComparisonRows, forecastResult, selectedSeries]);

  const modelsWithoutWape = useMemo(
    () =>
      seriesComparisonRows
        .filter((r) => r['Model Status'] !== 'Valid' || r.WAPE == null)
        .map((r) => ({
          model: String(r['Model Name'] ?? ''),
          reason: String(
            r['Status Reason'] || r['Selection Status'] || r['Model Status'] || 'Not evaluated',
          ),
        })),
    [seriesComparisonRows],
  );

  // Best Fit Distribution: summary when 1 model wins all, chart when 2+ models win
  const bestFitDistInfo = useMemo(() => {
    if (!forecastResult) return null;
    const theme = getThemeTokens();
    const counts = new Map<string, number>();
    const bestValues = Object.values(forecastResult.series_best_models);
    for (const modelName of bestValues) {
      counts.set(modelName, (counts.get(modelName) ?? 0) + 1);
    }
    const entries = Array.from(counts.entries()).sort((a, b) => b[1] - a[1]);
    const totalSeries = bestValues.length;
    if (entries.length === 0) return null;

    if (entries.length === 1) {
      const [winner, winCount] = entries[0];
      return {
        isSingleWinner: true as const,
        winner,
        winCount,
        totalSeries,
      };
    }

    const activeWinner = forecastResult.kpis.best_fit_model;
    const maxCount = entries.reduce((m, [, c]) => Math.max(m, c), 0);
    const niceSteps = [1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000];
    const minStep = Math.max(1, maxCount / 5);
    const yDtick =
      niceSteps.find((s) => s >= minStep) ?? Math.ceil(minStep / 500) * 500;
    const xModels = entries.map(([name]) => name);
    const countVals = entries.map(([, c]) => c);
    const traces: Data[] = [
      {
        type: 'bar',
        x: xModels,
        y: countVals,
        text: countVals.map((c) => String(c)),
        textposition: 'outside',
        cliponaxis: false,
        textfont: { size: 12, color: theme.textPrimary },
        marker: {
          color: entries.map(([name], i) =>
            name === activeWinner || i === 0 ? theme.chartForecast : theme.chartOtherAlt,
          ),
        },
        hovertemplate:
          `<b style="color:${theme.textPrimary}">%{x}</b><br><span style="color:${theme.textSecondary}">Best Fit Series:</span> <b style="color:${theme.textPrimary}">%{y:,d}</b><extra></extra>`,
      },
    ];
    const layout: Partial<Layout> = {
      title: { text: 'Best fit distribution' },
      yaxis: {
        title: { text: 'Number of Series' },
        dtick: yDtick,
        tickformat: ',d',
        rangemode: 'tozero',
        range: [0, maxCount > 0 ? maxCount * 1.18 : 5],
      },
      xaxis: {
        type: 'category',
        tickmode: 'array',
        tickvals: xModels,
        ticktext: xModels.map(formatModelAxisLabel),
        tickangle: 0,
        automargin: true,
      },
      margin: { b: 48 },
    };
    return {
      isSingleWinner: false as const,
      chart: { traces, layout },
    };
  }, [forecastResult]);

  if (!forecastResult || !sessionId) {
    return (
      <EmptyState
        title="No forecast generated yet"
        description="Run a forecast in Forecast configuration to view accuracy and projected demand."
        actions={
          <Button label="Go to forecast configuration" variant="primary" onClick={onBackToConfig} />
        }
      />
    );
  }

  const handleApplyOverride = async () => {
    if (!selectedSeries || !overrideModel) return;
    setStatusBanner(null);
    setIsUpdatingOverride(true);
    try {
      const updated = await overrideForecastModelApi(
        sessionId,
        selectedSeries,
        overrideModel,
        overrideReason,
      );
      onForecastUpdated(updated);
      setOverrideReason('');
      setStatusBanner({
        status: 'success',
        text: `Updated active model for "${selectedSeries}" to "${overrideModel}" and logged in audit history.`,
      });
    } catch (err) {
      setStatusBanner({
        status: 'error',
        text: err instanceof Error ? err.message : 'Failed to apply override.',
      });
    } finally {
      setIsUpdatingOverride(false);
    }
  };

  const handleExportWorkbook = async () => {
    setIsExporting(true);
    setStatusBanner(null);
    try {
      await downloadForecastWorkbook(sessionId, forecastResult.run_id);
    } catch (err) {
      setStatusBanner({
        status: 'error',
        text: err instanceof Error ? err.message : 'Excel export failed.',
      });
    } finally {
      setIsExporting(false);
    }
  };

  const selectedPeriodRows = useMemo<Array<Record<string, any>>>(
    () =>
      forecastResult.selected_forecasts
        .filter((r) => r['Series Key'] === selectedSeries)
        .map((r, i) => ({ ...r, __id: `${r.Period}-${r['Record Type']}-${i}` })),
    [forecastResult.selected_forecasts, selectedSeries],
  );

  const auditRows = useMemo<Array<Record<string, any>>>(
    () =>
      forecastResult.audit_log.map((r, i) => ({
        ...r,
        __id: String(r.id ?? i),
      })),
    [forecastResult.audit_log],
  );

  const plainSummary = useMemo(
    () => buildPlainForecastSummary(forecastResult),
    [forecastResult],
  );

  const selectedSeriesBest = forecastResult.series_best_models[selectedSeries];
  const selectedSeriesActive = forecastResult.series_selected_models[selectedSeries];
  const selectedSeriesMsg = forecastResult.series_messages[selectedSeries];

  const wapeSection = (
    <div className="fc-chart-section">
      {modelAccuracySpec && modelAccuracySpec.barCount > 0 ? (
        <PlotlyChart
          data={modelAccuracySpec.traces}
          layout={modelAccuracySpec.layout}
          height={Math.max(240, 76 + modelAccuracySpec.barCount * 34)}
        />
      ) : (
        <EmptyState
          isCompact
          title="No valid WAPE scores"
          description="No statistical algorithm met backtesting eligibility for this series."
        />
      )}
      {modelsWithoutWape.length > 0 ? (
        <div className="fc-excluded-list">
          <Text type="label" size="xsm" weight="semibold" color="secondary">
            Models without WAPE score ({modelsWithoutWape.length})
          </Text>
          {modelsWithoutWape.map((item) => (
            <div key={item.model} className="fc-excluded-item">
              <span className="fc-excluded-model">{item.model}:</span>
              <span>{item.reason}</span>
            </div>
          ))}
        </div>
      ) : null}
    </div>
  );

  return (
    <VStack gap={4} className="fc-page-container">
      <VStack gap={1}>
        <Heading level={1} weight="bold">
          Forecast results
        </Heading>
        <Text type="supporting" size="sm" color="secondary">
          {forecastResult.horizon} {forecastResult.frequency.toLowerCase()} periods · selected by{' '}
          {forecastResult.primary_metric}
        </Text>
        <Divider />
      </VStack>

      {statusBanner ? <Banner status={statusBanner.status} title={statusBanner.text} /> : null}

      {/* KPI Row */}
      <div className="fc-kpi-grid">
        <KpiCard
          label="Best fit model"
          value={forecastResult.kpis.best_fit_model}
          badgeLabel={
            forecastResult.kpis.override_count > 0
              ? `${forecastResult.kpis.override_count} override(s)`
              : undefined
          }
          badgeVariant="warning"
        />
        <KpiCard
          label="Backtesting WAPE"
          value={fmtMetric(forecastResult.kpis.backtesting_wape, '%')}
          sublabel="Validation average"
        />
        <KpiCard
          label="Forecast bias"
          value={fmtMetric(forecastResult.kpis.forecast_bias, '%')}
          sublabel="Positive = over-forecast"
        />
        <KpiCard
          label="Total forecast qty"
          value={fmtMetric(forecastResult.kpis.total_forecast_qty)}
          sublabel={`${forecastResult.horizon} future periods`}
        />
        <KpiCard
          label="Total actual qty"
          value={fmtMetric(forecastResult.kpis.total_historical_qty)}
          sublabel={`${forecastResult.kpis.series_count} series`}
        />
      </div>

      {/* Summary */}
      <Card padding={4}>
        <VStack gap={3}>
          <Heading level={3} weight="semibold">
            Summary
          </Heading>

          <div className="fc-summary-grid">
            <div className="fc-summary-block">
              <Text type="label" size="xsm" weight="semibold" color="secondary">
                Expected demand
              </Text>
              <Text type="body" size="sm" weight="semibold">
                {plainSummary.demand.headline}
              </Text>
              <Text type="supporting" size="xsm" color="secondary">
                {plainSummary.demand.detail}
              </Text>
            </div>

            <div className="fc-summary-block">
              <HStack hAlign="between" vAlign="center" gap={2}>
                <Text type="label" size="xsm" weight="semibold" color="secondary">
                  Forecast reliability
                </Text>
                {plainSummary.reliability.badgeVariant === 'warning' ? (
                  <Badge
                    label={plainSummary.reliability.badgeLabel}
                    variant="warning"
                  />
                ) : null}
              </HStack>
              <Text type="body" size="sm" weight="semibold">
                {plainSummary.reliability.headline}
              </Text>
              <Text type="supporting" size="xsm" color="secondary">
                {plainSummary.reliability.detail}
              </Text>
            </div>

            <div className="fc-summary-block">
              <HStack hAlign="between" vAlign="center" gap={2}>
                <Text type="label" size="xsm" weight="semibold" color="secondary">
                  Needs review
                </Text>
                {plainSummary.review.items.length > 0 ? (
                  <Badge
                    label={plainSummary.review.badgeLabel}
                    variant="warning"
                  />
                ) : null}
              </HStack>
              <Text type="body" size="sm" weight="semibold">
                {plainSummary.review.headline}
              </Text>
              <Text type="supporting" size="xsm" color="secondary">
                {plainSummary.review.detail}
              </Text>
              {plainSummary.review.items.length > 0 ? (
                <div className="fc-review-chips">
                  {plainSummary.review.items.slice(0, 5).map((item) => (
                    <button
                      key={item.seriesKey}
                      type="button"
                      title={item.reason}
                      data-active={selectedSeries === item.seriesKey}
                      className={
                        item.severity === 'high'
                          ? 'fc-review-chip fc-review-chip-high'
                          : 'fc-review-chip'
                      }
                      onClick={() => {
                        setSelectedSeries(item.seriesKey);
                        setActiveTab('charts');
                      }}
                    >
                      <span>{item.seriesKey}</span>
                      <span>· {item.shortReason}</span>
                    </button>
                  ))}
                </div>
              ) : null}
            </div>
          </div>
        </VStack>
      </Card>

      {/* Series Selector */}
      <div className="fc-series-toolbar">
        <div style={{ width: 'min(100%, 340px)' }}>
          <Selector
            label="Series"
            value={selectedSeries}
            onChange={setSelectedSeries}
            options={seriesKeys.map((k) => ({ value: k, label: k }))}
            hasSearch
            width="100%"
          />
        </div>
        <HStack gap={3} vAlign="center" wrap="wrap">
          <Text type="supporting" size="sm" color="secondary">
            Model: <strong>{selectedSeriesActive || 'N/A'}</strong>
          </Text>
          {selectedSeriesActive && selectedSeriesBest && selectedSeriesActive !== selectedSeriesBest ? (
            <Badge label={`Override (best fit: ${selectedSeriesBest})`} variant="warning" />
          ) : null}
          {selectedSeriesMsg ? (
            <Text type="supporting" size="xsm" color="secondary">
              {selectedSeriesMsg}
            </Text>
          ) : null}
        </HStack>
      </div>

      {/* View Switcher Tabs */}
      <Card padding={4}>
        <VStack gap={4}>
          <TabList value={activeTab} onChange={setActiveTab} hasDivider>
            <Tab value="charts" label="Charts" />
            <Tab value="workbench" label="Forecast grid" />
            <Tab value="comparison" label="Model comparison" />
            <Tab value="override" label={`Overrides (${auditRows.length})`} />
          </TabList>

          {activeTab === 'charts' ? (
            <VStack gap={5}>
              {/* 1. Main Chart: Actual vs Forecast */}
              {actualVsForecastSpec ? (
                <div className="fc-chart-section">
                  <PlotlyChart
                    data={actualVsForecastSpec.traces}
                    layout={actualVsForecastSpec.layout}
                    height={390}
                  />
                </div>
              ) : null}

              {/* Best Fit Summary when 1 model wins all series */}
              {bestFitDistInfo && bestFitDistInfo.isSingleWinner ? (
                <div className="fc-bestfit-banner">
                  <Text type="body" size="sm" weight="semibold">
                    {bestFitDistInfo.winner}: best fit for {bestFitDistInfo.winCount} of{' '}
                    {bestFitDistInfo.totalSeries} series
                  </Text>
                  <Text type="supporting" size="xsm" color="secondary">
                    Lowest backtesting error across all series.
                  </Text>
                </div>
              ) : null}

              <Divider />

              {/* 2. WAPE Horizontal Bars (+ optional Best Fit Distribution when 2+ models win) */}
              {bestFitDistInfo && !bestFitDistInfo.isSingleWinner ? (
                <div className="fc-chart-pair-grid">
                  {wapeSection}
                  <div className="fc-chart-section">
                    <PlotlyChart
                      data={bestFitDistInfo.chart.traces}
                      layout={bestFitDistInfo.chart.layout}
                      height={320}
                    />
                  </div>
                </div>
              ) : (
                wapeSection
              )}

              {/* 3. Model Forecast Comparison */}
              {multiModelTrendSpec ? (
                <div className="fc-chart-section">
                  <Divider />
                  <VStack gap={1} paddingBlockStart={3}>
                    <PlotlyChart
                      data={multiModelTrendSpec.traces}
                      layout={multiModelTrendSpec.layout}
                      height={350}
                    />
                    <Text type="supporting" size="xsm" color="secondary">
                      Showing top 3 models by default. Click legend items to toggle others.
                    </Text>
                  </VStack>
                </div>
              ) : null}
            </VStack>
          ) : null}

          {activeTab === 'comparison' ? (
            <ModelComparisonCard
              comparison={forecastResult.comparison}
              selectedSeries={selectedSeries}
              primaryMetric={forecastResult.primary_metric}
              seriesSelectedModels={forecastResult.series_selected_models}
              seriesBestModels={forecastResult.series_best_models}
            />
          ) : null}

          {activeTab === 'workbench' ? (
            <PeriodBreakdownCard
              seriesKey={selectedSeries}
              activeModel={selectedSeriesActive || 'N/A'}
              frequency={forecastResult.frequency}
              rows={selectedPeriodRows}
            />
          ) : null}

          {activeTab === 'override' ? (
            <VStack gap={5}>
              <Grid columns={{ minWidth: 220 }} gap={3} align="end">
                <Selector
                  label="Model for selected series"
                  value={overrideModel}
                  onChange={setOverrideModel}
                  isDisabled={validModelsForSeries.length === 0}
                  options={validModelsForSeries.map((m) => ({
                    value: m,
                    label: m === selectedSeriesBest ? `${m} (Best fit)` : m,
                  }))}
                  width="100%"
                />
                <TextInput
                  label="Reason"
                  value={overrideReason}
                  placeholder="e.g. Seasonal adjustment preference"
                  onChange={setOverrideReason}
                  width="100%"
                />
                <Button
                  label="Apply override"
                  variant="primary"
                  icon={<Check size={15} />}
                  isLoading={isUpdatingOverride}
                  isDisabled={!overrideModel}
                  onClick={handleApplyOverride}
                />
              </Grid>

              <VStack gap={2}>
                <Heading level={3} weight="semibold">
                  Override history
                </Heading>
                {auditRows.length === 0 ? (
                  <EmptyState
                    isCompact
                    title="No overrides recorded"
                    description="All series are using their automatically selected best-fit model."
                  />
                ) : (
                  <div className="fc-frozen-table">
                    <Table
                      data={auditRows}
                      idKey="__id"
                      density="compact"
                      isStriped
                      columns={Object.keys(auditRows[0])
                        .filter((k) => k !== '__id')
                        .map((col) => ({ key: col, header: col }))}
                    />
                  </div>
                )}
              </VStack>
            </VStack>
          ) : null}
        </VStack>
      </Card>

      <HStack hAlign="between" vAlign="center" wrap="wrap" gap={3}>
        <Button
          label="Back to configuration"
          variant="secondary"
          icon={<ArrowLeft size={15} />}
          onClick={onBackToConfig}
        />
        <Button
          label="Export Excel"
          variant="primary"
          icon={<Download size={15} />}
          isLoading={isExporting}
          onClick={handleExportWorkbook}
        />
      </HStack>
    </VStack>
  );
}
