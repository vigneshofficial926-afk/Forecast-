import { useEffect, useState } from 'react';
import { Badge } from '@astryxdesign/core/Badge';
import { Banner } from '@astryxdesign/core/Banner';
import { Button } from '@astryxdesign/core/Button';
import { Card } from '@astryxdesign/core/Card';
import { CheckboxInput } from '@astryxdesign/core/CheckboxInput';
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
import { ArrowLeft, ArrowRight, Bookmark, FolderOpen, Play, Sparkles } from 'lucide-react';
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
        description="Complete Stage 2 (Data Validation) before configuring and running forecasts."
        actions={<Button label="Go to Data Validation" variant="primary" onClick={onBackToValidation} />}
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

  return (
    <VStack gap={5} className="fc-page-container">
      <VStack gap={2}>
        <HStack hAlign="between" vAlign="center" wrap="wrap" gap={3}>
          <Heading level={1} weight="bold">
            Stage 3 · Forecast Configuration
          </Heading>
          <Badge
            label={hasForecastResult ? 'Forecast Ready' : 'Ready to Run'}
            variant={hasForecastResult ? 'success' : 'info'}
          />
        </HStack>
        <Text type="supporting" color="secondary">
          Configure planning horizon, product/location scope, rolling or expanding-window backtesting, and model hyperparameters.
        </Text>
      </VStack>
      <Divider />

      {bannerMsg ? <Banner status={bannerMsg.status} title={bannerMsg.text} /> : null}

      {/* Saved Presets */}
      <Card padding={4} elevation="none">
        <Grid columns={{ minWidth: 240 }} gap={4} align="end">
          <HStack gap={2} vAlign="end">
            <Selector
              label="Load Saved SQLite Preset"
              value={selectedPreset}
              onChange={setSelectedPreset}
              placeholder="No saved presets"
              isDisabled={savedConfigs.length === 0}
              options={savedConfigs.map((c) => ({ value: c, label: c }))}
              width="100%"
            />
            <Button
              label="Load"
              variant="secondary"
              icon={<FolderOpen size={15} />}
              isDisabled={!selectedPreset}
              onClick={handleLoadPreset}
            />
          </HStack>
          <HStack gap={2} vAlign="end">
            <TextInput
              label="Save Current Settings as Preset"
              value={newPresetName}
              onChange={setNewPresetName}
              width="100%"
            />
            <Button
              label="Save"
              variant="secondary"
              icon={<Bookmark size={15} />}
              onClick={handleSavePreset}
            />
          </HStack>
        </Grid>
      </Card>

      {/* Horizon & Scope */}
      <Card padding={5} elevation="low">
        <VStack gap={4}>
          <Heading level={3} weight="semibold">
            1. Horizon & Series Scope
          </Heading>
          <Grid columns={{ minWidth: 200 }} gap={3} align="end">
            <Selector
              label="Planning Frequency"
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
              label="Forecast Horizon"
              value={String(config.horizon)}
              onChange={(v) => onChangeConfig({ ...config, horizon: Number(v) })}
              options={horizonOptions}
              width="100%"
            />
            <NumberInput
              label="Seasonal Period (m)"
              value={config.params.seasonal_period}
              min={2}
              max={60}
              isIntegerOnly
              hasNumberSteppers
              onChange={(v) => updateParams({ seasonal_period: v })}
              width="100%"
            />
            <Selector
              label="Primary Selection Metric"
              value={config.primary_metric}
              onChange={(v) => onChangeConfig({ ...config, primary_metric: v })}
              options={metrics.map((m) => ({
                value: m,
                label: m === 'WAPE' ? 'WAPE (Recommended Default)' : m,
              }))}
              width="100%"
            />
            <DateInput
              label="Historical Start"
              value={asIsoDate(config.start_date || summary.min_date)}
              min={asIsoDate(summary.min_date)}
              max={asIsoDate(summary.max_date)}
              onChange={(v) => onChangeConfig({ ...config, start_date: v || summary.min_date })}
              width="100%"
            />
            <DateInput
              label="Historical End"
              value={asIsoDate(config.end_date || summary.max_date)}
              min={asIsoDate(summary.min_date)}
              max={asIsoDate(summary.max_date)}
              onChange={(v) => onChangeConfig({ ...config, end_date: v || summary.max_date })}
              width="100%"
            />
          </Grid>

          <HStack hAlign="between" vAlign="center" wrap="wrap" gap={3}>
            <CheckboxInput
              label="Auto-detect seasonal period per series via autocorrelation (ACF)"
              value={config.params.auto_seasonal_period}
              onChange={(c) => updateParams({ auto_seasonal_period: c })}
            />
            <Badge
              label={
                summary.detected_seasonal_acf != null
                  ? `Detected cycle: ${summary.detected_seasonal_period} periods (ACF ${summary.detected_seasonal_acf.toFixed(2)})`
                  : `Default cycle: ${config.params.seasonal_period} periods`
              }
              variant={summary.detected_seasonal_acf != null ? 'success' : 'info'}
            />
          </HStack>

          <Grid columns={{ minWidth: 260 }} gap={3}>
            <MultiSelector
              label="Products to Forecast"
              options={summary.products.map((p) => ({ value: p, label: p }))}
              value={config.products}
              onChange={(v) => onChangeConfig({ ...config, products: v })}
              hasSelectAll
              hasSearch
              triggerDisplay="count"
              width="100%"
            />
            <MultiSelector
              label="Locations to Forecast"
              options={summary.locations.map((l) => ({ value: l, label: l }))}
              value={config.locations}
              onChange={(v) => onChangeConfig({ ...config, locations: v })}
              hasSelectAll
              hasSearch
              triggerDisplay="count"
              width="100%"
            />
          </Grid>
        </VStack>
      </Card>

      {/* Models & Backtesting */}
      <Card padding={5} elevation="low">
        <VStack gap={4}>
          <Heading level={3} weight="semibold">
            2. Model Selection & Backtesting
          </Heading>
          <CheckboxInput
            label="Automatic model comparison across all 9 statistical algorithms (Select lowest-error Best Fit per Product + Location)"
            value={config.auto_compare}
            onChange={(checked) => onChangeConfig({ ...config, auto_compare: checked })}
          />
          <Grid columns={{ minWidth: 220 }} gap={3} align="end">
            <MultiSelector
              label="Algorithms Enabled"
              options={models.map((m) => ({ value: m, label: m }))}
              value={config.selected_models}
              isDisabled={config.auto_compare}
              onChange={(v) => onChangeConfig({ ...config, selected_models: v })}
              hasSelectAll
              triggerDisplay="count"
              width="100%"
            />
            <Selector
              label="Optional Global Manual Override"
              value={config.manual_model_pin || '(Auto-Select Best Model)'}
              onChange={(v) =>
                onChangeConfig({
                  ...config,
                  manual_model_pin: v === '(Auto-Select Best Model)' ? null : v,
                })
              }
              options={[
                { value: '(Auto-Select Best Model)', label: '(Auto-Select Best Model)' },
                ...models.map((m) => ({ value: m, label: m })),
              ]}
              width="100%"
            />
            <Selector
              label="Backtesting Strategy"
              value={config.backtest_strategy}
              onChange={(v) =>
                onChangeConfig({ ...config, backtest_strategy: v as 'expanding' | 'rolling' })
              }
              options={[
                { value: 'expanding', label: 'Expanding Window' },
                { value: 'rolling', label: 'Rolling Origin' },
              ]}
              width="100%"
            />
            <NumberInput
              label="Validation Folds"
              value={config.backtest_splits}
              min={1}
              max={6}
              step={1}
              isIntegerOnly
              hasNumberSteppers
              onChange={(v) => onChangeConfig({ ...config, backtest_splits: v })}
              width="100%"
            />
          </Grid>
        </VStack>
      </Card>

      {/* Algorithm Parameters */}
      <Card padding={5} elevation="low">
        <VStack gap={4}>
          <Heading level={3} weight="semibold">
            3. Statistical Algorithm Parameters
          </Heading>
          <TabList value={paramTab} onChange={setParamTab} hasDivider>
            <Tab value="smoothing" label="Smoothing & Trend" />
            <Tab value="averages" label="Moving Averages & Seasonality" />
            <Tab value="intermittent" label="Regression, Croston & Intervals" />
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
      </Card>

      {/* Run Actions + Navigation */}
      <HStack hAlign="between" vAlign="center" wrap="wrap" gap={3}>
        <Button
          label="Back to Data Validation"
          variant="secondary"
          icon={<ArrowLeft size={15} />}
          onClick={onBackToValidation}
        />

        <HStack gap={3} wrap="wrap">
          <Button
            label="Run Selected Models"
            variant="secondary"
            icon={<Play size={15} />}
            isLoading={isRunning}
            isDisabled={config.auto_compare}
            onClick={() => void executeForecast(false)}
          />
          <Button
            label="Run All Models (Auto Best Fit)"
            variant="primary"
            icon={<Sparkles size={15} />}
            isLoading={isRunning}
            onClick={() => void executeForecast(true)}
          />
          {hasForecastResult ? (
            <Button
              label="View Forecast Results"
              variant="secondary"
              endContent={<ArrowRight size={15} />}
              onClick={onGoToResults}
            />
          ) : null}
        </HStack>
      </HStack>
    </VStack>
  );
}
