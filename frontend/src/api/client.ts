import type {
  ActualsAnalyticsRequest,
  ActualsAnalyticsResponse,
  ForecastConfigState,
  ForecastResponse,
  HealthResponse,
  SessionSummary,
  ValidationRerunRequest,
  ValidationResponse,
} from '../types/api';

export interface MissingColumnField {
  key: 'date' | 'product_id' | 'quantity';
  label: string;
}

export class UploadMissingColumnsError extends Error {
  missingFields: MissingColumnField[];
  availableColumns: string[];
  sheetName: string | null;

  constructor(
    message: string,
    missingFields: MissingColumnField[],
    availableColumns: string[],
    sheetName: string | null = null,
  ) {
    super(message);
    this.name = 'UploadMissingColumnsError';
    this.missingFields = missingFields;
    this.availableColumns = availableColumns;
    this.sheetName = sheetName;
  }
}

async function handleResponse<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      const detail = data?.detail;
      if (detail && typeof detail === 'object' && Array.isArray(detail.missing_fields)) {
        throw new UploadMissingColumnsError(
          String(detail.message || message),
          detail.missing_fields,
          Array.isArray(detail.available_columns) ? detail.available_columns : [],
          detail.sheet_name ?? null,
        );
      }
      if (detail) {
        message = typeof detail === 'string' ? detail : JSON.stringify(detail);
      }
    } catch (err) {
      if (err instanceof UploadMissingColumnsError) throw err;
      const text = await res.text().catch(() => '');
      if (text) message = text;
    }
    throw new Error(message);
  }
  return res.json() as Promise<T>;
}

export async function fetchHealth(): Promise<HealthResponse> {
  const res = await fetch('/api/health');
  return handleResponse<HealthResponse>(res);
}

export interface UploadProgressState {
  step: string;
  progress: number;
  status: string;
}

export async function inspectExcelSheets(
  file: File,
  signal?: AbortSignal,
): Promise<string[]> {
  const form = new FormData();
  form.append('file', file);
  const res = await fetch('/api/actuals/sheets', { method: 'POST', body: form, signal });
  const data = await handleResponse<{ sheets: string[] }>(res);
  return data.sheets;
}

export async function fetchUploadProgress(
  uploadId: string,
  signal?: AbortSignal,
): Promise<UploadProgressState> {
  const res = await fetch(`/api/upload/progress/${encodeURIComponent(uploadId)}`, { signal });
  return handleResponse<UploadProgressState>(res);
}

export async function uploadActualsFile(
  file: File,
  sheetName?: string | null,
  sessionId?: string | null,
  manualOverrides?: Record<string, string>,
  uploadId?: string | null,
  signal?: AbortSignal,
): Promise<SessionSummary> {
  const form = new FormData();
  form.append('file', file);
  if (sheetName) form.append('sheet_name', sheetName);
  if (sessionId) form.append('session_id', sessionId);
  if (uploadId) form.append('upload_id', uploadId);
  if (manualOverrides && Object.keys(manualOverrides).length > 0) {
    form.append('manual_overrides', JSON.stringify(manualOverrides));
  }
  const res = await fetch('/api/upload', { method: 'POST', body: form, signal });
  return handleResponse<SessionSummary>(res);
}

export async function fetchActualsAnalytics(
  payload: ActualsAnalyticsRequest,
): Promise<ActualsAnalyticsResponse> {
  const res = await fetch('/api/actuals/analytics', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  return handleResponse<ActualsAnalyticsResponse>(res);
}

export async function downloadPivotExcel(payload: ActualsAnalyticsRequest): Promise<void> {
  const res = await fetch('/api/actuals/pivot-export', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    throw new Error('Could not export pivot table to Excel.');
  }
  const blob = await res.blob();
  triggerBlobDownload(blob, `forecastr_pivot_${payload.granularity.toLowerCase()}.xlsx`);
}

export async function fetchValidation(sessionId: string): Promise<ValidationResponse> {
  const res = await fetch(`/api/validation/${encodeURIComponent(sessionId)}`);
  return handleResponse<ValidationResponse>(res);
}

export async function rerunValidation(payload: ValidationRerunRequest): Promise<ValidationResponse> {
  const res = await fetch('/api/validation/rerun', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  return handleResponse<ValidationResponse>(res);
}

export async function listSavedConfigs(): Promise<string[]> {
  const res = await fetch('/api/configs');
  const data = await handleResponse<{
    configs: Array<string | { config_name?: string; name?: string }>;
  }>(res);
  return (data.configs ?? [])
    .map((item) => {
      if (typeof item === 'string') return item;
      if (item && typeof item === 'object') {
        return String(item.config_name ?? item.name ?? '');
      }
      return '';
    })
    .filter((name) => name.length > 0);
}

export async function loadSavedConfig(configName: string): Promise<Record<string, any>> {
  const res = await fetch(`/api/configs/${encodeURIComponent(configName)}`);
  const data = await handleResponse<{ config_name: string; config: Record<string, any> }>(res);
  return data.config;
}

export async function saveConfigPreset(configName: string, config: Record<string, any>): Promise<void> {
  const res = await fetch('/api/configs', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ config_name: configName, config }),
  });
  await handleResponse<{ status: string }>(res);
}

export async function runForecastPipelineApi(
  sessionId: string,
  config: ForecastConfigState,
): Promise<ForecastResponse> {
  const res = await fetch('/api/forecast/run', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ session_id: sessionId, ...config }),
  });
  return handleResponse<ForecastResponse>(res);
}

export async function overrideForecastModelApi(
  sessionId: string,
  seriesKey: string,
  newModel: string,
  overrideReason: string,
): Promise<ForecastResponse> {
  const res = await fetch('/api/forecast/override', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      session_id: sessionId,
      series_key: seriesKey,
      new_model: newModel,
      override_reason: overrideReason,
    }),
  });
  return handleResponse<ForecastResponse>(res);
}

export async function downloadForecastWorkbook(sessionId: string, runId: string): Promise<void> {
  const res = await fetch(`/api/forecast/export/${encodeURIComponent(sessionId)}`);
  if (!res.ok) {
    throw new Error('Could not export 5-sheet Excel report.');
  }
  const blob = await res.blob();
  triggerBlobDownload(blob, `forecastr_report_${runId}.xlsx`);
}

export async function resetSessionApi(sessionId: string): Promise<void> {
  await fetch(`/api/session/reset/${encodeURIComponent(sessionId)}`, { method: 'POST' });
}

export interface SeasonalityDetectionResponse {
  frequency: string;
  suggested_period: number;
  default_period: number;
  detected_count: number;
  sampled_count: number;
  top_acf: number | null;
}

export async function detectSeasonalityApi(
  sessionId: string,
  frequency: 'Weekly' | 'Monthly',
): Promise<SeasonalityDetectionResponse> {
  const res = await fetch(
    `/api/actuals/seasonality/${encodeURIComponent(sessionId)}?frequency=${encodeURIComponent(frequency)}`,
  );
  return handleResponse<SeasonalityDetectionResponse>(res);
}

function triggerBlobDownload(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
