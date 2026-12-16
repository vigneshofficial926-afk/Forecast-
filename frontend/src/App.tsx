import { useEffect, useState } from 'react';
import { AppShell } from '@astryxdesign/core/AppShell';
import { Banner } from '@astryxdesign/core/Banner';
import { fetchHealth, resetSessionApi } from './api/client';
import { SidebarNav } from './components/SidebarNav';
import { ActualsAnalysisPage } from './pages/ActualsAnalysisPage';
import { DataValidationPage } from './pages/DataValidationPage';
import { ForecastConfigurationPage } from './pages/ForecastConfigurationPage';
import { ForecastResultsPage } from './pages/ForecastResultsPage';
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
    seasonal_period: 52,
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
          seasonal_period: freq === 'Monthly' ? 12 : 52,
        },
      }));
      setForecastResult(null);
    }
  };

  const handleResetWorkflow = async () => {
    if (summary?.session_id) {
      await resetSessionApi(summary.session_id).catch(() => {});
    }
    setSummary(null);
    setForecastResult(null);
    setForecastConfig(DEFAULT_CONFIG);
    setActiveStage('actuals');
  };

  return (
    <AppShell
      height="fill"
      contentPadding={6}
      variant="elevated"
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
          onSelectStage={setActiveStage}
          summary={summary}
          version={health?.version ?? '0.2.0'}
          onResetWorkflow={() => void handleResetWorkflow()}
        />
      }
    >
      {activeStage === 'actuals' ? (
        <ActualsAnalysisPage
          summary={summary}
          onSessionUpdated={handleSessionUpdated}
          onResetWorkflow={() => void handleResetWorkflow()}
          onContinueToValidation={() => setActiveStage('validation')}
        />
      ) : null}

      {activeStage === 'validation' ? (
        <DataValidationPage
          summary={summary}
          onSessionUpdated={(s) => setSummary(s)}
          onBackToActuals={() => setActiveStage('actuals')}
          onContinueToConfig={() => setActiveStage('config')}
        />
      ) : null}

      {activeStage === 'config' ? (
        <ForecastConfigurationPage
          summary={summary}
          health={health}
          config={forecastConfig}
          onChangeConfig={setForecastConfig}
          hasForecastResult={Boolean(forecastResult)}
          onForecastSuccess={(res) => {
            setForecastResult(res);
            setSummary(res.summary);
            setActiveStage('results');
          }}
          onBackToValidation={() => setActiveStage('validation')}
          onGoToResults={() => setActiveStage('results')}
        />
      ) : null}

      {activeStage === 'results' ? (
        <ForecastResultsPage
          sessionId={summary?.session_id ?? null}
          forecastResult={forecastResult}
          onForecastUpdated={(res) => {
            setForecastResult(res);
            setSummary(res.summary);
          }}
          onBackToConfig={() => setActiveStage('config')}
        />
      ) : null}
    </AppShell>
  );
}
