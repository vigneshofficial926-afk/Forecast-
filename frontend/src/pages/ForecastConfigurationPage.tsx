import { useEffect, useState } from 'react';
import { Banner } from '@astryxdesign/core/Banner';
import { Button } from '@astryxdesign/core/Button';
import { Card } from '@astryxdesign/core/Card';
import { CheckboxInput } from '@astryxdesign/core/CheckboxInput';
import { Collapsible } from '@astryxdesign/core/Collapsible';
import { DateInput } from '@astryxdesign/core/DateInput';
import { Divider } from '@astryxdesign/core/Divider';
import { EmptyState } from '@astryxdesign/core/EmptyState';
import { Grid } from '@astryxdesign/core/Grid';
import { Heading } from '@astryxdesign/core/Heading';
import { HStack } from '@astryxdesign/core/HStack';
import { MultiSelector } from '@astryxdesign/core/MultiSelector';
import { NumberInput } from '@astryxdesign/core/NumberInput';
import { Selector } from '@astryxdesign/core/Selector';
import { Tab, TabList } from '@astryxdesign/core/TabList';
import { Text } from '@astryxdesign/core/Text';
import { TextInput } from '@astryxdesign/core/TextInput';
import { VStack } from '@astryxdesign/core/VStack';
import { ArrowLeft, ArrowRight, Bookmark, FolderOpen, Play } from 'lucide-react';
import {
  detectSeasonalityApi,
  listSavedConfigs,
  loadSavedConfig,
  runForecastPipelineApi,
  saveConfigPreset,
} from '../api/client';
import type {
  ForecastConfigState,
  ForecastResponse,
  HealthResponse,
  SessionSummary,
} from '../types/api';

type IsoDate = `${number}${number}${number}${number}-${number}${number}-${number}${number}`;

const asIsoDate = (val: string | null | undefined): IsoDate | undefined => {
  if (!val || !/^\d{4}-\d{2}-\d{2}$/.test(val)) return undefined;
  return val as IsoDate;
};

const METRIC_FULL_LABELS: Record<string, string> = {
  WAPE: 'Weighted Absolute % Error (WAPE)',
  MAE: 'Mean Absolute Error (MAE)',
  RMSE: 'Root Mean Squared Error (RMSE)',
  MAPE: 'Mean Absolute % Error (MAPE)',
};

interface ForecastConfigurationPageProps {
  summary: SessionSummary | null;
  health: HealthResponse | null;
  config: ForecastConfigState;
  onChangeConfig: (next: ForecastConfigState) => void;
  hasForecastResult: boolean;
  onForecastSuccess: (res: ForecastResponse) => void;
  onBackToValidation: () => void;
  onGoToResults: () => void;
}

export function ForecastConfigurationPage({
  summary,
  health,
  config,
  onChangeConfig,
  hasForecastResult,
  onForecastSuccess,
  onBackToValidation,
  onGoToResults,
}: ForecastConfigurationPageProps) {
  const models = health?.models ?? [
    'Naive Forecast',
    'Seasonal Naive Forecast',
    'Simple Moving Average',
    'Weighted Moving Average',
    'Simple Exponential Smoothing',
    "Holt's Linear Trend",
    'Holt-Winters Exponential Smoothing',
    'Linear Regression',
    "Croston's Method",
  ];
  const metrics = health?.metrics ?? ['WAPE', 'MAE', 'RMSE', 'MAPE'];
  const weeklyHorizons = health?.weekly_horizons ?? [4, 8, 12, 26, 52];
  const monthlyHorizons = health?.monthly_horizons ?? [3, 6, 12];

  const [savedConfigs, setSavedConfigs] = useState<string[]>([]);
  const [selectedPreset, setSelectedPreset] = useState<string>('');
  const [newPresetName, setNewPresetName] = useState<string>('default_forecast_preset');
  const [wmaText, setWmaText] = useState<string>(config.params.wma_weights.join(', '));
  const [paramTab, setParamTab] = useState<string>('smoothing');

  const [isRunning, setIsRunning] = useState(false);
  const [bannerMsg, setBannerMsg] = useState<{ status: 'success' | 'error'; text: string } | null>(
    null,
  );

  useEffect(() => {
    listSavedConfigs()
      .then((names) => {
        setSavedConfigs(names);
        if (names.length > 0 && !selectedPreset) setSelectedPreset(names[0]);
      })
      .catch(() => {});
  }, []);

  if (!summary || !summary.stage_status.validation_complete) {
    return (
      <EmptyState
        title="Validation not complete"
        description="Finish Data validation before configuring and running forecasts."
        actions={<Button label="Go to data validation" variant="primary" onClick={onBackToValidation} />}
      />
    );
  }

  const horizonOptions = (config.frequency === 'Weekly' ? weeklyHorizons : monthlyHorizons).map(
    (h) => ({
      value: String(h),
      label: `${h} ${config.frequency === 'Weekly' ? 'weeks' : 'months'}`,
    }),
  );

  const updateParams = (patch: Partial<ForecastConfigState['params']>) => {
    onChangeConfig({
      ...config,
      params: { ...config.params, ...patch },
    });
  };

  const parseWmaWeights = (): number[] => {
    const nums = wmaText
      .split(',')
      .map((s) => Number(s.trim()))
      .filter((n) => !Number.isNaN(n) && n > 0);
    return nums.length > 0 ? nums : [0.1, 0.2, 0.3, 0.4];
  };

  const handleLoadPreset = async () => {
    if (!selectedPreset) return;
    setBannerMsg(null);
    try {
      const loaded = await loadSavedConfig(selectedPreset);
      const next: ForecastConfigState = {
        ...config,
        frequency: (loaded.frequency as 'Weekly' | 'Monthly') || config.frequency,
        horizon: Number(loaded.horizon || config.horizon),
        primary_metric: String(loaded.primary_metric || config.primary_metric),
        auto_compare: loaded.auto_compare !== undefined ? Boolean(loaded.auto_compare) : config.auto_compare,
        selected_models: Array.isArray(loaded.selected_models) ? loaded.selected_models : config.selected_models,
        backtest_strategy: (loaded.backtest_strategy as 'expanding' | 'rolling') || config.backtest_strategy,
        backtest_splits: Number(loaded.backtest_splits || config.backtest_splits),
        params: {
          ...config.params,
          ...(loaded.params || {}),
        },
      };
      onChangeConfig(next);
      setWmaText((next.params.wma_weights || [0.1, 0.2, 0.3, 0.4]).join(', '));
      setBannerMsg({ status: 'success', text: `Loaded preset "${selectedPreset}".` });
    } catch (err) {
      setBannerMsg({
        status: 'error',
        text: err instanceof Error ? err.message : 'Could not load preset.',
      });
    }
  };

  const handleSavePreset = async () => {
    if (!newPresetName.trim()) return;
    setBannerMsg(null);
    const parsedConfig: ForecastConfigState = {
      ...config,
      params: { ...config.params, wma_weights: parseWmaWeights() },
    };
    try {
      await saveConfigPreset(newPresetName.trim(), parsedConfig);
      const names = await listSavedConfigs();
      setSavedConfigs(names);
      setSelectedPreset(newPresetName.trim());
      setBannerMsg({ status: 'success', text: `Saved configuration preset "${newPresetName.trim()}".` });
    } catch (err) {
      setBannerMsg({
        status: 'error',
        text: err instanceof Error ? err.message : 'Could not save preset.',
      });
    }
  };

  const executeForecast = async (runAll: boolean) => {
    setBannerMsg(null);
    if (!runAll && config.selected_models.length === 0) {
      setBannerMsg({ status: 'error', text: 'Select at least one statistical algorithm to run.' });
      return;
    }

    const payload: ForecastConfigState = {
      ...config,
      auto_compare: runAll ? true : config.auto_compare,
      selected_models: runAll ? models : config.selected_models,
      params: {
        ...config.params,
        wma_weights: parseWmaWeights(),
      },
    };
    onChangeConfig(payload);

    setIsRunning(true);
    try {
      const res = await runForecastPipelineApi(summary.session_id, payload);
      onForecastSuccess(res);
    } catch (err) {
      setBannerMsg({
        status: 'error',
        text: err instanceof Error ? err.message : 'Forecast generation failed.',
      });
    } finally {
      setIsRunning(false);
    }
  };

  const seriesCount =
    config.products.length === 0 || config.locations.length === 0
      ? 0
      : config.products.length === summary.products.length &&
          config.locations.length === summary.locations.length
        ? summary.series_count
        : config.products.length * config.locations.length;
  const activeModelCount = config.auto_compare ? models.length : config.selected_models.length;
  const horizonUnit =
    config.frequency === 'Weekly'
      ? config.horizon === 1
        ? 'week'
        : 'weeks'
      : config.horizon === 1
        ? 'month'
        : 'months';
  const runSummaryText = `${seriesCount.toLocaleString()} series · ${config.horizon} ${horizonUnit} · ${activeModelCount} ${activeModelCount === 1 ? 'model' : 'models'}`;

  return (
    <VStack gap={4} className="fc-page-container">
      <VStack gap={1}>
        <Heading level={1} weight="bold">
          Forecast configuration
        </Heading>
        <Text type="supporting" size="sm" color="secondary">
          Choose forecast horizon, scope, and model settings.
        </Text>
        <Divider />
      </VStack>

      {bannerMsg ? <Banner status={bannerMsg.status} title={bannerMsg.text} /> : null}

      {/* Saved Presets — compact toolbar */}
      <div className="fc-preset-bar">
        <Selector
          label="Load preset"
          value={selectedPreset}
          onChange={setSelectedPreset}
          placeholder="No saved presets"
          isDisabled={savedConfigs.length === 0 || isRunning}
          options={savedConfigs.map((c) => ({ value: c, label: c }))}
          width="100%"
        />
        <Button
          label="Load"
          variant="secondary"
          size="sm"
          icon={<FolderOpen size={14} />}
          isDisabled={!selectedPreset || isRunning}
          onClick={handleLoadPreset}
        />
        <TextInput
          label="Save preset"
          value={newPresetName}
          isDisabled={isRunning}
          onChange={setNewPresetName}
          width="100%"
        />
        <Button
          label="Save"
          variant="secondary"
          size="sm"
          icon={<Bookmark size={14} />}
          isDisabled={!newPresetName.trim() || isRunning}
          onClick={handleSavePreset}
        />
      </div>

      {/* Horizon & Scope */}
      <Card padding={4}>
        <VStack gap={3}>
          <Heading level={3} weight="semibold">
            Horizon &amp; scope
          </Heading>
          <div className="fc-config-grid-3">
            <Selector
              label="Frequency"
              value={config.frequency}
              onChange={(val) => {
                const nextFreq = val as 'Weekly' | 'Monthly';
                const validHorizons = nextFreq === 'Weekly' ? weeklyHorizons : monthlyHorizons;
                const nextHorizon = validHorizons.includes(config.horizon)
                  ? config.horizon
                  : nextFreq === 'Weekly'
                    ? 12
                    : 6;
                const fallbackM = nextFreq === 'Weekly' ? 52 : 12;
                const nextConfig: ForecastConfigState = {
                  ...config,
                  frequency: nextFreq,
                  horizon: nextHorizon,
                  params: {
                    ...config.params,
                    seasonal_period: fallbackM,
                  },
                };
                onChangeConfig(nextConfig);
                detectSeasonalityApi(summary.session_id, nextFreq)
                  .then((info) => {
                    onChangeConfig({
                      ...nextConfig,
                      params: {
                        ...nextConfig.params,
                        seasonal_period: info.suggested_period,
                      },
                    });
                  })
                  .catch(() => {});
              }}
              options={[
                { value: 'Weekly', label: 'Weekly' },
                { value: 'Monthly', label: 'Monthly' },
              ]}
              width="100%"
            />
            <Selector
              label="Forecast horizon"
              labelTooltip="Number of future weeks or months to project beyond the last historical period."
              value={String(config.horizon)}
              onChange={(v) => onChangeConfig({ ...config, horizon: Number(v) })}
              options={horizonOptions}
              width="100%"
            />
            <NumberInput
              label="Seasonal period (m)"
              value={config.params.seasonal_period}
              min={2}
              max={60}
              isIntegerOnly
              hasNumberSteppers
              onChange={(v) => updateParams({ seasonal_period: v })}
              width="100%"
            />
            <Selector
              label="Selection metric"
              labelTooltip="WAPE scales error by total volume and stays safe when actuals contain zeros."
              value={config.primary_metric}
              onChange={(v) => onChangeConfig({ ...config, primary_metric: v })}
              options={metrics.map((m) => ({
                value: m,
                label: METRIC_FULL_LABELS[m] || m,
              }))}
              width="100%"
            />
            <DateInput
              label="Historical start"
              value={asIsoDate(config.start_date || summary.min_date)}
              min={asIsoDate(summary.min_date)}
              max={asIsoDate(summary.max_date)}
              onChange={(v) => onChangeConfig({ ...config, start_date: v || summary.min_date })}
              width="100%"
            />
            <DateInput
              label="Historical end"
              value={asIsoDate(config.end_date || summary.max_date)}
              min={asIsoDate(summary.min_date)}
              max={asIsoDate(summary.max_date)}
              onChange={(v) => onChangeConfig({ ...config, end_date: v || summary.max_date })}
              width="100%"
            />
          </div>

          <VStack gap={1}>
            <HStack gap={3} vAlign="center" wrap="wrap">
              <CheckboxInput
                label="Auto-detect seasonal cycle per series"
                value={config.params.auto_seasonal_period}
                onChange={(c) => updateParams({ auto_seasonal_period: c })}
              />
              <Text type="supporting" size="xsm" color="secondary" hasTabularNumbers>
                {summary.detected_seasonal_acf != null
                  ? `Detected cycle: ${summary.detected_seasonal_period} periods (ACF ${summary.detected_seasonal_acf.toFixed(2)})`
                  : `Fallback cycle: ${config.params.seasonal_period} periods`}
              </Text>
            </HStack>
            <span className="fc-helper-text">
              {config.params.auto_seasonal_period
                ? 'Series with 8+ periods detect their own cycle; Seasonal period (m) is used as a fallback.'
                : 'Every series uses the Seasonal period (m) set above.'}
            </span>
          </VStack>

          <div className="fc-config-grid-2">
            <MultiSelector
              label="Products"
              options={summary.products.map((p) => ({ value: p, label: p }))}
              value={config.products}
              onChange={(v) => onChangeConfig({ ...config, products: v })}
              hasSelectAll
              hasSearch
              triggerDisplay="count"
              width="100%"
            />
            <MultiSelector
              label="Locations"
              options={summary.locations.map((l) => ({ value: l, label: l }))}
              value={config.locations}
              onChange={(v) => onChangeConfig({ ...config, locations: v })}
              hasSelectAll
              hasSearch
              triggerDisplay="count"
              width="100%"
            />
          </div>
        </VStack>
      </Card>

      {/* Models & Backtesting */}
      <Card padding={4}>
        <VStack gap={3}>
          <Heading level={3} weight="semibold">
            Models &amp; backtesting
          </Heading>
          <CheckboxInput
            label="Automatically compare all 9 models per series"
            value={config.auto_compare}
            onChange={(checked) => onChangeConfig({ ...config, auto_compare: checked })}
          />

          {config.auto_compare ? (
            <div className="fc-info-note">
              Tests all {models.length} models on each series and picks the lowest-error fit. Uncheck to choose models manually.
            </div>
          ) : null}

          <div className={config.auto_compare ? 'fc-config-grid-3' : 'fc-config-grid-4'}>
            {!config.auto_compare ? (
              <MultiSelector
                label="Models enabled"
                options={models.map((m) => ({ value: m, label: m }))}
                value={config.selected_models}
                onChange={(v) => onChangeConfig({ ...config, selected_models: v })}
                hasSelectAll
                triggerDisplay="count"
                width="100%"
              />
            ) : null}
            <Selector
              label="Pin one model"
              value={config.manual_model_pin || '(Auto-Select Best Model)'}
              onChange={(v) =>
                onChangeConfig({
                  ...config,
                  manual_model_pin: v === '(Auto-Select Best Model)' ? null : v,
                })
              }
              options={[
                { value: '(Auto-Select Best Model)', label: 'Automatic (best fit)' },
                ...models.map((m) => ({ value: m, label: m })),
              ]}
              width="100%"
            />
            <Selector
              label="Backtesting strategy"
              labelTooltip="Expanding window uses all prior history; rolling origin keeps a fixed-length training window."
              value={config.backtest_strategy}
              onChange={(v) =>
                onChangeConfig({ ...config, backtest_strategy: v as 'expanding' | 'rolling' })
              }
              options={[
                { value: 'expanding', label: 'Expanding window' },
                { value: 'rolling', label: 'Rolling origin' },
              ]}
              width="100%"
            />
            <NumberInput
              label="Validation folds"
              labelTooltip="Number of chronological backtest splits evaluated per series without future leakage."
              value={config.backtest_splits}
              min={1}
              max={6}
              step={1}
              isIntegerOnly
              hasNumberSteppers
              onChange={(v) => onChangeConfig({ ...config, backtest_splits: v })}
              width="100%"
            />
          </div>
        </VStack>
      </Card>

      {/* Algorithm Parameters — collapsed by default under Advanced settings */}
      <Card padding={4}>
        <Collapsible
          defaultIsOpen={false}
          chevronPosition="end"
          trigger={
            <Heading level={3} weight="semibold">
              Advanced model parameters
            </Heading>
          }
        >
          <VStack gap={3} paddingBlockStart={3}>
            <TabList value={paramTab} onChange={setParamTab} hasDivider>
              <Tab value="smoothing" label="Smoothing & trend" />
              <Tab value="averages" label="Moving averages" />
              <Tab value="intermittent" label="Regression, Croston & intervals" />
            </TabList>

            {paramTab === 'smoothing' ? (
              <Grid columns={{ minWidth: 210 }} gap={3} align="end">
                <Selector
                  label="Holt-Winters Trend Component"
                  value={config.params.hw_trend ?? 'none'}
                  onChange={(v) => updateParams({ hw_trend: v === 'none' ? null : v })}
                  options={[
                    { value: 'add', label: 'Additive (add)' },
                    { value: 'mul', label: 'Multiplicative (mul)' },
                    { value: 'none', label: 'None' },
                  ]}
                  width="100%"
                />
                <Selector
                  label="Holt-Winters Seasonal Component"
                  value={config.params.hw_seasonal ?? 'none'}
                  onChange={(v) => updateParams({ hw_seasonal: v === 'none' ? null : v })}
                  options={[
                    { value: 'add', label: 'Additive (add)' },
                    { value: 'mul', label: 'Multiplicative (mul)' },
                    { value: 'none', label: 'None' },
                  ]}
                  width="100%"
                />
                <CheckboxInput
                  label="Dampen Holt Linear trend"
                  value={config.params.holt_damped_trend}
                  onChange={(c) => updateParams({ holt_damped_trend: c })}
                />
                <CheckboxInput
                  label="Dampen Holt-Winters trend"
                  value={config.params.hw_damped_trend}
                  onChange={(c) => updateParams({ hw_damped_trend: c })}
                />
              </Grid>
            ) : null}

            {paramTab === 'averages' ? (
              <Grid columns={{ minWidth: 210 }} gap={3} align="end">
                <NumberInput
                  label="Moving Average Window"
                  value={config.params.ma_window}
                  min={2}
                  max={24}
                  isIntegerOnly
                  hasNumberSteppers
                  onChange={(v) => updateParams({ ma_window: v })}
                  width="100%"
                />
                <TextInput
                  label="WMA Weights (comma-separated)"
                  value={wmaText}
                  onChange={setWmaText}
                  width="100%"
                />
              </Grid>
            ) : null}

            {paramTab === 'intermittent' ? (
              <Grid columns={{ minWidth: 210 }} gap={3} align="end">
                <Selector
                  label="Croston Variant"
                  value={config.params.croston_method}
                  onChange={(v) => updateParams({ croston_method: v })}
                  options={[
                    { value: 'classic', label: 'Classic Croston' },
                    { value: 'sba', label: 'Syntetos-Boylan (SBA)' },
                  ]}
                  width="100%"
                />
                <NumberInput
                  label="Croston Alpha"
                  value={config.params.croston_alpha}
                  min={0.01}
                  max={0.99}
                  step={0.05}
                  onChange={(v) => updateParams({ croston_alpha: v })}
                  width="100%"
                />
                <NumberInput
                  label="Confidence Interval Level"
                  value={config.params.confidence_level}
                  min={0.5}
                  max={0.99}
                  step={0.05}
                  onChange={(v) => updateParams({ confidence_level: v })}
                  width="100%"
                />
                <CheckboxInput
                  label="Linear Regression: include seasonal harmonics"
                  value={config.params.lr_include_seasonality}
                  onChange={(c) => updateParams({ lr_include_seasonality: c })}
                />
                <CheckboxInput
                  label="Restrict Croston to intermittent series"
                  value={config.params.croston_require_intermittent}
                  onChange={(c) => updateParams({ croston_require_intermittent: c })}
                />
              </Grid>
            ) : null}
          </VStack>
        </Collapsible>
      </Card>

      {/* Sticky Bottom Run Bar */}
      <div className="fc-sticky-action-bar">
        <Button
          label="Back"
          variant="secondary"
          icon={<ArrowLeft size={15} />}
          isDisabled={isRunning}
          onClick={onBackToValidation}
        />

        <HStack gap={3} vAlign="center" wrap="wrap">
          <span className="fc-run-summary">{runSummaryText}</span>

          {!config.auto_compare ? (
            <Button
              label={isRunning ? 'Running…' : 'Run selected'}
              variant="secondary"
              icon={<Play size={15} />}
              isLoading={isRunning}
              isDisabled={isRunning || config.selected_models.length === 0}
              onClick={() => void executeForecast(false)}
            />
          ) : null}

          <Button
            label={isRunning ? 'Generating…' : 'Run forecast'}
            variant="primary"
            icon={<Play size={15} />}
            isLoading={isRunning}
            isDisabled={isRunning}
            onClick={() => void executeForecast(true)}
          />

          {hasForecastResult ? (
            <Button
              label="View results"
              variant="secondary"
              endContent={<ArrowRight size={15} />}
              isDisabled={isRunning}
              onClick={onGoToResults}
            />
          ) : null}
        </HStack>
      </div>
    </VStack>
  );
}
