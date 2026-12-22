import { Suspense, lazy, useEffect, useState } from 'react';
import { AlertDialog } from '@astryxdesign/core/AlertDialog';
import { AppShell } from '@astryxdesign/core/AppShell';
import { Banner } from '@astryxdesign/core/Banner';
import { Card } from '@astryxdesign/core/Card';
import { HStack } from '@astryxdesign/core/HStack';
import { Text } from '@astryxdesign/core/Text';
import { fetchHealth, resetSessionApi } from './api/client';
import { SidebarNav } from './components/SidebarNav';
import { ActualsAnalysisPage } from './pages/ActualsAnalysisPage';

const DataValidationPage = lazy(() =>
  import('./pages/DataValidationPage').then((m) => ({ default: m.DataValidationPage })),
);
const ForecastConfigurationPage = lazy(() =>
  import('./pages/ForecastConfigurationPage').then((m) => ({
    default: m.ForecastConfigurationPage,
  })),
);
const ForecastResultsPage = lazy(() =>
  import('./pages/ForecastResultsPage').then((m) => ({ default: m.ForecastResultsPage })),
);

function StageLoadingFallback() {
  return (
    <Card padding={6}>
      <HStack gap={3} vAlign="center">
        <span className="fc-upload-spinner" aria-hidden="true" />
        <Text size="sm" color="secondary">
          Loading stage workspace…
        </Text>
      </HStack>
    </Card>
  );
}
import type {
  ForecastConfigState,
  ForecastResponse,
  HealthResponse,
  SessionSummary,
  WorkflowStageId,
} from './types/api';

const DEFAULT_CONFIG: ForecastConfigState = {
  frequency: 'Weekly',
  horizon: 12,
  primary_metric: 'WAPE',
  products: [],
  locations: [],
  start_date: null,
  end_date: null,
  auto_compare: true,
  selected_models: [
    'Naive Forecast',
    'Seasonal Naive Forecast',
    'Simple Moving Average',
    'Weighted Moving Average',
    'Simple Exponential Smoothing',
    "Holt's Linear Trend",
    'Holt-Winters Exponential Smoothing',
    'Linear Regression',
    "Croston's Method",
  ],
  manual_model_pin: null,
  backtest_strategy: 'expanding',
  backtest_splits: 3,
  params: {
    ma_window: 4,
    wma_weights: [0.1, 0.2, 0.3, 0.4],
    seasonal_period: 12,
    auto_seasonal_period: true,
    ses_alpha: null,
    holt_alpha: null,
    holt_beta: null,
    holt_damped_trend: false,
    hw_trend: 'add',
    hw_seasonal: 'add',
    hw_damped_trend: false,
    lr_include_seasonality: true,
    croston_alpha: 0.1,
    croston_method: 'classic',
    croston_require_intermittent: true,
    confidence_level: 0.95,
  },
};

export default function App() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [apiOffline, setApiOffline] = useState(false);

  const [activeStage, setActiveStage] = useState<WorkflowStageId>('actuals');
  const [summary, setSummary] = useState<SessionSummary | null>(null);
  const [forecastConfig, setForecastConfig] = useState<ForecastConfigState>(DEFAULT_CONFIG);
  const [forecastResult, setForecastResult] = useState<ForecastResponse | null>(null);
  const [validationReviewed, setValidationReviewed] = useState(false);
  const [resultsViewed, setResultsViewed] = useState(false);
  const [isResetDialogOpen, setIsResetDialogOpen] = useState(false);
  const [isResetting, setIsResetting] = useState(false);

  useEffect(() => {
    fetchHealth()
      .then((h) => {
        setHealth(h);
        setApiOffline(false);
      })
      .catch(() => {
        setApiOffline(true);
      });
  }, []);

  const handleSessionUpdated = (nextSummary: SessionSummary) => {
    const isNewDataset =
      !summary ||
      summary.session_id !== nextSummary.session_id ||
      summary.filename !== nextSummary.filename;

    setSummary(nextSummary);

    if (isNewDataset) {
      const freq = nextSummary.planning_frequency === 'Monthly' ? 'Monthly' : 'Weekly';
      setForecastConfig((prev) => ({
        ...prev,
        frequency: freq,
        horizon: freq === 'Monthly' ? 6 : 12,
        products: nextSummary.products,
        locations: nextSummary.locations,
        start_date: nextSummary.min_date,
        end_date: nextSummary.max_date,
        selected_models: health?.models ?? prev.selected_models,
        params: {
          ...prev.params,
          seasonal_period:
            nextSummary.detected_seasonal_period ?? (freq === 'Monthly' ? 12 : 52),
          auto_seasonal_period: true,
        },
      }));
      setForecastResult(null);
      setValidationReviewed(false);
      setResultsViewed(false);
    }
  };

  const handleSelectStage = (stage: WorkflowStageId) => {
    setActiveStage(stage);
    if (stage === 'validation' && nextValidationReady(summary)) {
      setValidationReviewed(true);
    }
    if (stage === 'results' && summary?.stage_status.forecast_complete) {
      setResultsViewed(true);
    }
  };

  const nextValidationReady = (s: SessionSummary | null) =>
    Boolean(s?.stage_status.actuals_complete && s?.stage_status.validation_complete);

  const handleResetWorkflow = async () => {
    setIsResetting(true);
    try {
      if (summary?.session_id) {
        await resetSessionApi(summary.session_id).catch(() => {});
      }
      setSummary(null);
      setForecastResult(null);
      setForecastConfig(DEFAULT_CONFIG);
      setValidationReviewed(false);
      setResultsViewed(false);
      setActiveStage('actuals');
      setIsResetDialogOpen(false);
    } finally {
      setIsResetting(false);
    }
  };

  const requestResetWorkflow = () => {
    if (!summary) return;
    setIsResetDialogOpen(true);
  };

  return (
    <AppShell
      height="fill"
      contentPadding={4}
      variant="wash"
      banner={
        apiOffline ? (
          <Banner
            status="error"
            title="Backend API unavailable"
            description="Could not connect to Forecastr FastAPI server on /api/health."
          />
        ) : undefined
      }
      sideNav={
        <SidebarNav
          activeStage={activeStage}
          onSelectStage={handleSelectStage}
          summary={summary}
          validationReviewed={validationReviewed}
          resultsViewed={resultsViewed}
          version={health?.version ?? '0.2.0'}
          onResetWorkflow={requestResetWorkflow}
        />
      }
    >
      {activeStage === 'actuals' ? (
        <ActualsAnalysisPage
          summary={summary}
          onSessionUpdated={handleSessionUpdated}
          onResetWorkflow={requestResetWorkflow}
          onContinueToValidation={() => handleSelectStage('validation')}
        />
      ) : null}

      {activeStage === 'validation' ? (
        <Suspense fallback={<StageLoadingFallback />}>
          <DataValidationPage
            summary={summary}
            onSessionUpdated={(s) => {
              setSummary(s);
              if (s.stage_status.validation_complete) {
                setValidationReviewed(true);
              }
            }}
            onBackToActuals={() => handleSelectStage('actuals')}
            onContinueToConfig={() => {
              if (summary?.stage_status.validation_complete) {
                setValidationReviewed(true);
              }
              handleSelectStage('config');
            }}
          />
        </Suspense>
      ) : null}

      {activeStage === 'config' ? (
        <Suspense fallback={<StageLoadingFallback />}>
          <ForecastConfigurationPage
            summary={summary}
            health={health}
            config={forecastConfig}
            onChangeConfig={setForecastConfig}
            hasForecastResult={Boolean(forecastResult)}
            onForecastSuccess={(res) => {
              setForecastResult(res);
              setSummary(res.summary);
              setResultsViewed(true);
              setActiveStage('results');
            }}
            onBackToValidation={() => handleSelectStage('validation')}
            onGoToResults={() => handleSelectStage('results')}
          />
        </Suspense>
      ) : null}

      {activeStage === 'results' ? (
        <Suspense fallback={<StageLoadingFallback />}>
          <ForecastResultsPage
            sessionId={summary?.session_id ?? null}
            forecastResult={forecastResult}
            onForecastUpdated={(res) => {
              setForecastResult(res);
              setSummary(res.summary);
            }}
            onBackToConfig={() => handleSelectStage('config')}
          />
        </Suspense>
      ) : null}

      <AlertDialog
        isOpen={isResetDialogOpen}
        onOpenChange={setIsResetDialogOpen}
        title="Reset workflow?"
        description="This will clear the loaded dataset, validation changes, model configuration, and generated forecast results."
        cancelLabel="Cancel"
        actionLabel="Reset workflow"
        actionVariant="destructive"
        isActionLoading={isResetting}
        onAction={() => void handleResetWorkflow()}
      />
    </AppShell>
  );
}
