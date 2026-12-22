export type WorkflowStageId = 'actuals' | 'validation' | 'config' | 'results';

export interface StageStatusFlags {
  actuals_complete: boolean;
  validation_complete: boolean;
  forecast_complete: boolean;
}

export interface SessionSummary {
  session_id: string;
  filename: string;
  sheet_name?: string | null;
  raw_rows: number;
  planning_frequency: 'Daily' | 'Weekly' | 'Monthly';
  min_date: string;
  max_date: string;
  products: string[];
  locations: string[];
  series_count: number;
  last_refresh: string;
  detected_seasonal_period?: number;
  detected_seasonal_acf?: number | null;
  stage_status: StageStatusFlags;
  column_mapping: Record<string, string | null>;
}

export interface HealthResponse {
  status: string;
  version: string;
  app_title: string;
  app_subtitle: string;
  models: string[];
  metrics: string[];
  weekly_horizons: number[];
  monthly_horizons: number[];
}

export interface ActualsAnalyticsRequest {
  session_id: string;
  products: string[];
  locations: string[];
  start_date: string | null;
  end_date: string | null;
  granularity: 'Daily' | 'Weekly' | 'Monthly';
  trend_level: 'Day' | 'Month' | 'Year';
  yoy_overlay: boolean;
  top_n: number;
  pivot_rows: string[];
  pivot_col: string | null;
  pivot_value: string;
  pivot_aggs: string[];
}

export interface ActualsAnalyticsResponse {
  empty: boolean;
  summary: SessionSummary;
  granularity?: string;
  trend_level?: 'Day' | 'Month' | 'Year';
  kpis?: {
    total_volume: number;
    avg_monthly_volume: number;
    months_count: number;
    active_skus: number;
    locations: number;
    yoy_growth_pct: number | null;
    yoy_label?: string;
  };
  trend_series?: Array<{ Period: string; 'Actual Quantity': number }>;
  yoy_series?: Array<{ Period: string; 'Actual Quantity': number }>;
  top_products?: Array<{ 'Product ID': string; 'Actual Quantity': number }>;
  top_locations?: Array<{ 'Location ID': string; 'Actual Quantity': number }>;
  heatmap?: {
    years: string[];
    months: string[];
    z: number[][];
  };
  pivot?: {
    columns: string[];
    rows: Array<Record<string, string | number | null>>;
  };
}

export interface ValidationResponse {
  summary: SessionSummary;
  total_rows: number;
  valid_rows: number;
  invalid_rows: number;
  is_valid: boolean;
  counts: {
    duplicates?: number;
    missing_dates?: number;
    invalid_dates?: number;
    missing_product_ids?: number;
    null_quantities?: number;
    negative_quantities?: number;
    missing_periods?: number;
    outliers?: number;
    [key: string]: number | undefined;
  };
  summary_messages: string[];
  policies: {
    frequency: 'Weekly' | 'Monthly';
    negative_policy: 'exclude' | 'zero' | 'keep';
    duplicate_policy: 'aggregate' | 'keep_last' | 'drop';
    fill_missing: boolean;
  };
  issues: Array<Record<string, any>>;
  flagged_rows: Array<Record<string, any>>;
  missing_periods: Array<Record<string, any>>;
}

export interface ValidationRerunRequest {
  session_id: string;
  frequency: 'Weekly' | 'Monthly';
  negative_policy: 'exclude' | 'zero' | 'keep';
  duplicate_policy: 'aggregate' | 'keep_last' | 'drop';
  fill_missing: boolean;
  edits: Array<Record<string, any>>;
  exclude_rows: number[];
  reset_to_original: boolean;
}

export interface ForecastParametersPayload {
  ma_window: number;
  wma_weights: number[];
  seasonal_period: number;
  auto_seasonal_period: boolean;
  ses_alpha: number | null;
  holt_alpha: number | null;
  holt_beta: number | null;
  holt_damped_trend: boolean;
  hw_trend: string | null;
  hw_seasonal: string | null;
  hw_damped_trend: boolean;
  lr_include_seasonality: boolean;
  croston_alpha: number;
  croston_method: string;
  croston_require_intermittent: boolean;
  confidence_level: number;
}

export interface ForecastConfigState {
  frequency: 'Weekly' | 'Monthly';
  horizon: number;
  primary_metric: string;
  products: string[];
  locations: string[];
  start_date: string | null;
  end_date: string | null;
  auto_compare: boolean;
  selected_models: string[];
  manual_model_pin: string | null;
  backtest_strategy: 'expanding' | 'rolling';
  backtest_splits: number;
  params: ForecastParametersPayload;
}

export interface ForecastResponse {
  summary: SessionSummary;
  run_id: string;
  created_at: string;
  frequency: string;
  horizon: number;
  primary_metric: string;
  kpis: {
    best_fit_model: string;
    backtesting_wape: number | null;
    forecast_bias: number | null;
    total_forecast_qty: number;
    total_historical_qty: number;
    series_count: number;
    override_count: number;
  };
  series_best_models: Record<string, string>;
  series_selected_models: Record<string, string>;
  series_eligibility_status: Record<string, string>;
  series_messages: Record<string, string>;
  workbench: Array<Record<string, any>>;
  comparison: Array<Record<string, any>>;
  selected_forecasts: Array<Record<string, any>>;
  all_forecasts: Array<Record<string, any>>;
  audit_log: Array<Record<string, any>>;
}
