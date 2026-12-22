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
import { PeriodBreakdownCard } from '../components/PeriodBreakdownCard';
import { PlotlyChart } from '../components/PlotlyChart';
import type { ForecastResponse } from '../types/api';

interface ForecastResultsPageProps {
  sessionId: string | null;
  forecastResult: ForecastResponse | null;
  onForecastUpdated: (res: ForecastResponse) => void;
  onBackToConfig: () => void;
}

const fmtMetric = (v: number | null | undefined, suffix = ''): string => {
  if (v === null || v === undefined || Number.isNaN(v)) return '—';
  return `${v.toLocaleString(undefined, { maximumFractionDigits: 2 })}${suffix}`;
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
        line: { color: '#0f2a4a', width: 2.5 },
        marker: { color: '#0f2a4a', size: 6, symbol: 'circle' },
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
          name: 'Upper Bound',
          x: boundX,
          y: upperY,
          line: {
            color: 'rgba(15, 42, 74, 0.52)',
            width: 1.3,
            dash: '4px,4px' as unknown as 'dash',
          },
          showlegend: false,
          hoverinfo: 'skip',
        },
        {
          type: 'scatter',
          mode: 'lines',
          name: 'Confidence Interval',
          x: boundX,
          y: lowerY,
          line: {
            color: 'rgba(15, 42, 74, 0.52)',
            width: 1.3,
            dash: '4px,4px' as unknown as 'dash',
          },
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
          color: '#0f2a4a',
          width: 2.4,
          dash: '4px,3px' as unknown as 'dash',
        },
        showlegend: false,
        hoverinfo: 'skip',
      });
    }

    traces.push({
      type: 'scatter',
      mode: 'lines+markers',
      name: `Selected Forecast (${forecastResult.series_selected_models[selectedSeries] || ''})`,
      x: fcRows.map((r) => r.Period),
      y: fcRows.map((r) => r.Forecast),
      line: {
        color: '#0f2a4a',
        width: 2.4,
        dash: '4px,3px' as unknown as 'dash',
      },
      marker: {
        color: '#0f2a4a',
        size: 6.5,
        symbol: 'circle',
        line: { color: '#ffffff', width: 1 },
      },
    });

    const firstFcPeriod = firstFc?.Period;

    const layout: Partial<Layout> = {
      title: {
        text: `Historical Actual vs Forecast · ${selectedSeries}`,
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
              line: { color: 'rgba(148, 163, 184, 0.55)', width: 3 },
              layer: 'below',
            },
          ]
        : undefined,
      annotations: undefined,
    };

    return { traces, layout };
  }, [forecastResult, selectedSeries]);

  // Chart B: Multi-model Future Forecast Trend for selected series
  const multiModelTrendSpec = useMemo(() => {
    if (!forecastResult || !selectedSeries) return null;
    const rows = forecastResult.all_forecasts.filter((r) => r['Series Key'] === selectedSeries);
    const byModel = new Map<string, Array<Record<string, any>>>();
    for (const r of rows) {
      const m = String(r['Model Name']);
      if (!byModel.has(m)) byModel.set(m, []);
      byModel.get(m)!.push(r);
    }
    const palette = [
      '#0f2a4a',
      '#14b8a6',
      '#2563eb',
      '#d97706',
      '#7c3aed',
      '#dc2626',
      '#059669',
      '#db2777',
      '#475569',
    ];
    const traces: Data[] = Array.from(byModel.entries()).map(([modelName, mRows], idx) => ({
      type: 'scatter',
      mode: 'lines+markers',
      name: modelName,
      x: mRows.map((r) => r.Period),
      y: mRows.map((r) => r.Forecast),
      line: { color: palette[idx % palette.length], width: 2 },
      marker: { size: 5 },
    }));

    const layout: Partial<Layout> = {
      title: {
        text: `Future Forecast Comparison Across Models · ${selectedSeries}`,
      },
      xaxis: { title: { text: 'Future Period' } },
      yaxis: { title: { text: 'Forecast Quantity' } },
      margin: { t: 132 },
    };
    return { traces, layout };
  }, [forecastResult, selectedSeries]);

  // Chart C: Model-wise Backtesting Accuracy (WAPE)
  const modelAccuracySpec = useMemo(() => {
    const valid = seriesComparisonRows
      .filter((r) => r['Model Status'] === 'Valid' && r.WAPE != null)
      .sort((a, b) => Number(a.WAPE) - Number(b.WAPE));
    const best = forecastResult?.series_best_models[selectedSeries];
    const xModels = valid.map((r) => String(r['Model Name']));
    const traces: Data[] = [
      {
        type: 'bar',
        x: xModels,
        y: valid.map((r) => Number(r.WAPE)),
        marker: {
          color: valid.map((r) => (r['Model Name'] === best ? '#14b8a6' : '#0f2a4a')),
        },
      },
    ];
    const layout: Partial<Layout> = {
      title: { text: 'Model Backtesting WAPE % (Lower is Better)' },
      xaxis: {
        type: 'category',
        tickmode: 'array',
        tickvals: xModels,
        ticktext: xModels.map(formatModelAxisLabel),
        tickangle: 0,
        automargin: true,
      },
      yaxis: { title: { text: 'WAPE %' } },
      margin: { b: 64 },
    };
    return { traces, layout };
  }, [seriesComparisonRows, forecastResult, selectedSeries]);

  // Chart D: Best Fit Model Distribution across all series
  const bestFitDistSpec = useMemo(() => {
    if (!forecastResult) return null;
    const counts = new Map<string, number>();
    for (const modelName of Object.values(forecastResult.series_best_models)) {
      counts.set(modelName, (counts.get(modelName) ?? 0) + 1);
    }
    const entries = Array.from(counts.entries()).sort((a, b) => b[1] - a[1]);
    const maxCount = entries.reduce((m, [, c]) => Math.max(m, c), 0);
    const niceSteps = [1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000];
    const minStep = Math.max(1, maxCount / 5);
    const yDtick =
      niceSteps.find((s) => s >= minStep) ?? Math.ceil(minStep / 500) * 500;
    const xModels = entries.map(([name]) => name);
    const traces: Data[] = [
      {
        type: 'bar',
        x: xModels,
        y: entries.map(([, c]) => c),
        marker: { color: '#0f2a4a' },
      },
    ];
    const layout: Partial<Layout> = {
      title: { text: 'Best Fit Model Distribution Across Series' },
      yaxis: {
        title: { text: 'Number of Series' },
        dtick: yDtick,
        tickformat: ',d',
        rangemode: 'tozero',
      },
      xaxis: {
        type: 'category',
        tickmode: 'array',
        tickvals: xModels,
        ticktext: xModels.map(formatModelAxisLabel),
        tickangle: 0,
        automargin: true,
      },
      margin: { b: 64 },
    };
    return { traces, layout };
  }, [forecastResult]);

  if (!forecastResult || !sessionId) {
    return (
      <EmptyState
        title="No forecast generated yet"
        description="Run automatic model comparison or selected algorithms in Stage 3 to inspect backtesting accuracy and future demand."
        actions={
          <Button label="Go to Forecast Configuration" variant="primary" onClick={onBackToConfig} />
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

  const allComparisonRows = useMemo<Array<Record<string, any>>>(
    () =>
      forecastResult.comparison.map((r, i) => ({
        ...r,
        __id: `${r['Series Key']}-${r['Model Name']}-${i}`,
      })),
    [forecastResult.comparison],
  );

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

  const selectedSeriesBest = forecastResult.series_best_models[selectedSeries];
  const selectedSeriesActive = forecastResult.series_selected_models[selectedSeries];
  const selectedSeriesMsg = forecastResult.series_messages[selectedSeries];

  return (
    <VStack gap={5} className="fc-page-container">
      <VStack gap={2}>
        <HStack hAlign="between" vAlign="center" wrap="wrap" gap={3}>
          <Heading level={1} weight="bold">
            Stage 4 · Forecast Results
          </Heading>
          <HStack gap={2} vAlign="center">
            <Badge label={`Run ${forecastResult.run_id}`} variant="info" />
            <Button
              label="Export 5-Sheet Excel"
              variant="primary"
              size="sm"
              icon={<Download size={15} />}
              isLoading={isExporting}
              onClick={handleExportWorkbook}
            />
          </HStack>
        </HStack>
        <Text type="supporting" color="secondary">
          Automatic Best Fit selection via {forecastResult.primary_metric} backtesting across{' '}
          {forecastResult.horizon} {forecastResult.frequency.toLowerCase()} horizon periods.
        </Text>
      </VStack>
      <Divider />

      {statusBanner ? <Banner status={statusBanner.status} title={statusBanner.text} /> : null}

      {/* KPI Row */}
      <Grid columns={{ minWidth: 185 }} gap={3}>
        <KpiCard
          label="Best Fit Model"
          value={forecastResult.kpis.best_fit_model}
          badgeLabel={
            forecastResult.kpis.override_count > 0
              ? `${forecastResult.kpis.override_count} override(s)`
              : 'Auto Best Fit'
          }
          badgeVariant={forecastResult.kpis.override_count > 0 ? 'warning' : 'success'}
        />
        <KpiCard
          label="Backtesting WAPE"
          value={fmtMetric(forecastResult.kpis.backtesting_wape, '%')}
          sublabel="Validation average"
        />
        <KpiCard
          label="Forecast Bias"
          value={fmtMetric(forecastResult.kpis.forecast_bias, '%')}
          sublabel="Positive = over-forecast"
        />
        <KpiCard
          label="Total Forecast Quantity"
          value={fmtMetric(forecastResult.kpis.total_forecast_qty)}
          sublabel={`${forecastResult.horizon} future periods`}
        />
        <KpiCard
          label="Total Historical Actual"
          value={fmtMetric(forecastResult.kpis.total_historical_qty)}
          sublabel={`${forecastResult.kpis.series_count} series evaluated`}
        />
      </Grid>

      {/* Series Selector */}
      <Card padding={4} elevation="none">
        <HStack hAlign="between" vAlign="center" wrap="wrap" gap={3}>
          <Selector
            label="Inspect Product + Location Series"
            value={selectedSeries}
            onChange={setSelectedSeries}
            options={seriesKeys.map((k) => ({ value: k, label: k }))}
            hasSearch
            width={340}
          />
          <HStack gap={2} vAlign="center" wrap="wrap">
            <Badge label={`Best Fit: ${selectedSeriesBest || 'N/A'}`} variant="success" />
            <Badge
              label={`Active: ${selectedSeriesActive || 'N/A'}`}
              variant={selectedSeriesActive !== selectedSeriesBest ? 'warning' : 'info'}
            />
          </HStack>
        </HStack>
        {selectedSeriesMsg ? (
          <Text type="supporting" size="xsm" color="secondary" as="p">
            {selectedSeriesMsg}
          </Text>
        ) : null}
      </Card>

      {/* View Switcher Tabs */}
      <Card padding={5} elevation="low">
        <VStack gap={4}>
          <TabList value={activeTab} onChange={setActiveTab} hasDivider>
            <Tab value="charts" label="Dashboard & Charts" />
            <Tab value="workbench" label="Demand Forecast Grid" />
            <Tab value="comparison" label="Model Comparison Table" />
            <Tab value="override" label={`Manual Override & Audit (${auditRows.length})`} />
          </TabList>

          {activeTab === 'charts' ? (
            <VStack gap={5}>
              {actualVsForecastSpec ? (
                <PlotlyChart
                  data={actualVsForecastSpec.traces}
                  layout={actualVsForecastSpec.layout}
                  height={400}
                />
              ) : null}
              <Grid columns={{ minWidth: 360 }} gap={4}>
                {modelAccuracySpec ? (
                  <PlotlyChart
                    data={modelAccuracySpec.traces}
                    layout={modelAccuracySpec.layout}
                    height={360}
                  />
                ) : null}
                {bestFitDistSpec ? (
                  <PlotlyChart
                    data={bestFitDistSpec.traces}
                    layout={bestFitDistSpec.layout}
                    height={360}
                  />
                ) : null}
              </Grid>
              {multiModelTrendSpec ? (
                <PlotlyChart
                  data={multiModelTrendSpec.traces}
                  layout={multiModelTrendSpec.layout}
                  height={380}
                />
              ) : null}
            </VStack>
          ) : null}

          {activeTab === 'comparison' ? (
            <div className="fc-frozen-table">
              <Table
                data={allComparisonRows}
                idKey="__id"
                density="compact"
                isStriped
                hasHover
                columns={[
                  { key: 'Product ID', header: 'Product' },
                  { key: 'Location ID', header: 'Location' },
                  { key: 'Model Name', header: 'Model Name' },
                  {
                    key: 'WAPE',
                    header: 'WAPE %',
                    align: 'end',
                    renderCell: (r) => <Text hasTabularNumbers>{fmtMetric(r.WAPE, '%')}</Text>,
                  },
                  {
                    key: 'MAE',
                    header: 'MAE',
                    align: 'end',
                    renderCell: (r) => <Text hasTabularNumbers>{fmtMetric(r.MAE)}</Text>,
                  },
                  {
                    key: 'RMSE',
                    header: 'RMSE',
                    align: 'end',
                    renderCell: (r) => <Text hasTabularNumbers>{fmtMetric(r.RMSE)}</Text>,
                  },
                  {
                    key: 'MAPE',
                    header: 'MAPE %',
                    align: 'end',
                    renderCell: (r) => <Text hasTabularNumbers>{fmtMetric(r.MAPE, '%')}</Text>,
                  },
                  {
                    key: 'Forecast Bias',
                    header: 'Bias %',
                    align: 'end',
                    renderCell: (r) => (
                      <Text hasTabularNumbers>{fmtMetric(r['Forecast Bias'], '%')}</Text>
                    ),
                  },
                  { key: 'Model Rank', header: 'Rank', align: 'end' },
                  {
                    key: 'Selection Status',
                    header: 'Selection Status',
                    renderCell: (r) => {
                      const st = String(r['Selection Status'] || r['Model Status'] || '');
                      const variant = st.includes('Best Fit (Active)')
                        ? 'success'
                        : st.includes('Manual')
                          ? 'warning'
                          : r['Model Status'] === 'Valid'
                            ? 'neutral'
                            : 'error';
                      return <Badge label={st} variant={variant} />;
                    },
                  },
                  { key: 'Status Reason', header: 'Notes' },
                ]}
              />
            </div>
          ) : null}

          {activeTab === 'workbench' ? (
            <PeriodBreakdownCard
              seriesKey={selectedSeries}
              activeModel={selectedSeriesActive || 'N/A'}
              rows={selectedPeriodRows}
            />
          ) : null}

          {activeTab === 'override' ? (
            <VStack gap={5}>
              <Grid columns={{ minWidth: 220 }} gap={3} align="end">
                <Selector
                  label="Override Model for Selected Series"
                  value={overrideModel}
                  onChange={setOverrideModel}
                  isDisabled={validModelsForSeries.length === 0}
                  options={validModelsForSeries.map((m) => ({
                    value: m,
                    label: m === selectedSeriesBest ? `${m} (Auto Best Fit)` : m,
                  }))}
                  width="100%"
                />
                <TextInput
                  label="Override Reason"
                  value={overrideReason}
                  placeholder="e.g. Analyst domain preference for seasonality"
                  onChange={setOverrideReason}
                  width="100%"
                />
                <Button
                  label="Apply Model Override"
                  variant="primary"
                  icon={<Check size={15} />}
                  isLoading={isUpdatingOverride}
                  isDisabled={!overrideModel}
                  onClick={handleApplyOverride}
                />
              </Grid>

              <VStack gap={2}>
                <Heading level={4} weight="semibold">
                  Manual Override Audit History (SQLite)
                </Heading>
                {auditRows.length === 0 ? (
                  <EmptyState
                    isCompact
                    title="No manual overrides recorded"
                    description="All series are currently using their automatically selected Best Fit models."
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
          label="Adjust Forecast Configuration"
          variant="secondary"
          icon={<ArrowLeft size={15} />}
          onClick={onBackToConfig}
        />
        <Button
          label="Download 5-Sheet Excel Workbook"
          variant="primary"
          icon={<Download size={15} />}
          isLoading={isExporting}
          onClick={handleExportWorkbook}
        />
      </HStack>
    </VStack>
  );
}
