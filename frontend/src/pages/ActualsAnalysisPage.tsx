import { useEffect, useMemo, useRef, useState } from 'react';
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
import { SegmentedControl, SegmentedControlItem } from '@astryxdesign/core/SegmentedControl';
import { Selector } from '@astryxdesign/core/Selector';
import { Slider } from '@astryxdesign/core/Slider';
import { Table } from '@astryxdesign/core/Table';
import { Tab, TabList } from '@astryxdesign/core/TabList';
import { Text } from '@astryxdesign/core/Text';
import { Tooltip } from '@astryxdesign/core/Tooltip';
import { VStack } from '@astryxdesign/core/VStack';
import {
  ArrowRight,
  Calendar,
  CalendarDays,
  CalendarRange,
  Check,
  Download,
  FileSpreadsheet,
  RotateCcw,
  UploadCloud,
} from 'lucide-react';
import type { Data, Layout } from 'plotly.js';
import {
  downloadPivotExcel,
  fetchActualsAnalytics,
  fetchUploadProgress,
  inspectExcelSheets,
  type MissingColumnField,
  uploadActualsFile,
  UploadMissingColumnsError,
} from '../api/client';
import { KpiCard } from '../components/KpiCard';
import { PlotlyChart } from '../components/PlotlyChart';
import { getThemeTokens } from '../styles/themeTokens';
import type {
  ActualsAnalyticsResponse,
  SessionSummary,
} from '../types/api';
import {
  formatCompactNumber,
  formatCount,
  formatQuantity,
} from '../utils/numberFormat';

interface ActualsAnalysisPageProps {
  summary: SessionSummary | null;
  onSessionUpdated: (summary: SessionSummary) => void;
  onResetWorkflow: () => void;
  onContinueToValidation: () => void;
}

type IsoDate = `${number}${number}${number}${number}-${number}${number}-${number}${number}`;

const asIsoDate = (val: string | null | undefined): IsoDate | undefined => {
  if (!val || !/^\d{4}-\d{2}-\d{2}$/.test(val)) return undefined;
  return val as IsoDate;
};

const SHORT_MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

function parseIsoDateParts(iso: string): { year: number; month: number; day: number } | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso.trim());
  if (!m) return null;
  return { year: Number(m[1]), month: Number(m[2]), day: Number(m[3]) };
}

function fmtMonthYear(year: number, month: number): string {
  return `${SHORT_MONTHS[Math.max(0, Math.min(11, month - 1))]} '${String(year).slice(-2)}`;
}

function formatYoYComparedPeriods(
  yoyLabel: string | undefined,
  trendSeries: Array<{ Period: string; 'Actual Quantity': number }> | undefined,
  startDate: string,
  endDate: string,
): string {
  const rawDates = (trendSeries ?? []).map((p) => String(p.Period).slice(0, 10)).filter(Boolean);
  const latestIso = rawDates.length > 0 ? rawDates[rawDates.length - 1] : endDate;
  const earliestIso = rawDates.length > 0 ? rawDates[0] : startDate;
  const latest = latestIso ? parseIsoDateParts(latestIso) : null;
  const earliest = earliestIso ? parseIsoDateParts(earliestIso) : null;

  if (yoyLabel === 'Last 12m vs prior 12m' && latest) {
    let startMonth = latest.month + 1;
    let startYear = latest.year - 1;
    if (startMonth > 12) {
      startMonth -= 12;
      startYear += 1;
    }
    const recentRange = `${fmtMonthYear(startYear, startMonth)}–${fmtMonthYear(latest.year, latest.month)}`;
    const priorRange = `${fmtMonthYear(startYear - 1, startMonth)}–${fmtMonthYear(latest.year - 1, latest.month)}`;
    return `${recentRange} vs ${priorRange}`;
  }

  if (yoyLabel && yoyLabel.startsWith('Matched ') && earliest && latest) {
    const overlapStartYear = earliest.year + 1;
    const overlapStartMonth = earliest.month;
    const countMatch = /^Matched\s+(\d+[wm])/i.exec(yoyLabel);
    const countSuffix = countMatch ? ` (${countMatch[1]})` : '';
    const recentRange = `${fmtMonthYear(overlapStartYear, overlapStartMonth)}–${fmtMonthYear(latest.year, latest.month)}`;
    const priorRange = `${fmtMonthYear(overlapStartYear - 1, overlapStartMonth)}–${fmtMonthYear(latest.year - 1, latest.month)}`;
    return `${recentRange} vs ${priorRange}${countSuffix}`;
  }

  return yoyLabel || 'Requires >12m overlap';
}

function findCompleteYearExtrema(
  series: Array<{ Period: string; 'Actual Quantity': number }>,
  level: 'Day' | 'Month' | 'Year',
): {
  peaks: Array<{ x: string; y: number; text: string }>;
  lows: Array<{ x: string; y: number; text: string }>;
} {
  if (level === 'Year' || series.length === 0) {
    return { peaks: [], lows: [] };
  }

  const byYear = new Map<
    string,
    { months: Set<string>; points: Array<{ x: string; y: number }> }
  >();

  for (const row of series) {
    const p = String(row.Period ?? '');
    const yVal = Number(row['Actual Quantity']);
    if (p.length < 7 || !Number.isFinite(yVal)) continue;
    const yr = p.slice(0, 4);
    const ym = p.slice(0, 7);
    let bucket = byYear.get(yr);
    if (!bucket) {
      bucket = { months: new Set(), points: [] };
      byYear.set(yr, bucket);
    }
    bucket.months.add(ym);
    bucket.points.push({ x: p, y: yVal });
  }

  const peaks: Array<{ x: string; y: number; text: string }> = [];
  const lows: Array<{ x: string; y: number; text: string }> = [];

  for (const [, bucket] of byYear.entries()) {
    const isComplete =
      level === 'Month'
        ? bucket.months.size >= 12
        : bucket.months.size >= 12 && bucket.points.length >= 360;
    if (!isComplete || bucket.points.length < 2) continue;

    let maxPt = bucket.points[0];
    let minPt = bucket.points[0];
    for (const pt of bucket.points) {
      if (pt.y > maxPt.y) maxPt = pt;
      if (pt.y < minPt.y) minPt = pt;
    }
    if (maxPt.y > minPt.y) {
      peaks.push({ x: maxPt.x, y: maxPt.y, text: `Peak ${formatCompactNumber(maxPt.y)}` });
      lows.push({ x: minPt.x, y: minPt.y, text: `Low ${formatCompactNumber(minPt.y)}` });
    }
  }

  return { peaks, lows };
}

type UploadStatus = 'idle' | 'processing' | 'done' | 'error';

const UPLOAD_STEPS = [
  'Reading file',
  'Detecting columns',
  'Cleaning data',
  'Aggregating by period',
  'Finalizing',
] as const;

const formatFileSize = (bytes: number): string => {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
};

async function computeFileHash(file: File): Promise<string> {
  try {
    if (window.crypto?.subtle) {
      const buf = await file.arrayBuffer();
      const digest = await window.crypto.subtle.digest('SHA-256', buf);
      return Array.from(new Uint8Array(digest))
        .map((b) => b.toString(16).padStart(2, '0'))
        .join('');
    }
  } catch {
    // Fallback metadata fingerprint when subtle crypto is unavailable
  }
  return `${file.name}:${file.size}:${file.lastModified}`;
}

export function ActualsAnalysisPage({
  summary,
  onSessionUpdated,
  onResetWorkflow,
  onContinueToValidation,
}: ActualsAnalysisPageProps) {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const abortControllerRef = useRef<AbortController | null>(null);
  const uploadLockRef = useRef<boolean>(false);

  const [isDragging, setIsDragging] = useState(false);
  const [uploadStatus, setUploadStatus] = useState<UploadStatus>(summary ? 'done' : 'idle');
  const [fileInputKey, setFileInputKey] = useState(0);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [activeFileInfo, setActiveFileInfo] = useState<{ name: string; size: number } | null>(null);
  const [uploadStep, setUploadStep] = useState<string>('Reading file');
  const [uploadPct, setUploadPct] = useState<number>(0);
  const [loadedFileSignature, setLoadedFileSignature] = useState<string | null>(null);
  const [pendingFile, setPendingFile] = useState<File | null>(null);
  const [pendingFileHash, setPendingFileHash] = useState<string | null>(null);
  const [sheetOptions, setSheetOptions] = useState<string[]>([]);
  const [selectedSheet, setSelectedSheet] = useState<string>('');
  const [safetyNet, setSafetyNet] = useState<{
    file: File;
    fileHash: string;
    sheetName: string | null;
    missingFields: MissingColumnField[];
    availableColumns: string[];
  } | null>(null);
  const [safetyOverrides, setSafetyOverrides] = useState<Record<string, string>>({});

  const isProcessing = uploadStatus === 'processing';
  const isUploaderLocked = isProcessing || Boolean(pendingFile) || Boolean(safetyNet);

  // Prevent browser from navigating away if files are dropped outside dropzone or while locked
  useEffect(() => {
    const preventWindowDrop = (e: DragEvent) => {
      e.preventDefault();
    };
    window.addEventListener('dragover', preventWindowDrop);
    window.addEventListener('drop', preventWindowDrop);
    return () => {
      window.removeEventListener('dragover', preventWindowDrop);
      window.removeEventListener('drop', preventWindowDrop);
    };
  }, []);

  // Analytics filter state
  const [selectedProducts, setSelectedProducts] = useState<string[]>([]);
  const [selectedLocations, setSelectedLocations] = useState<string[]>([]);
  const [startDate, setStartDate] = useState<string>('');
  const [endDate, setEndDate] = useState<string>('');
  const [granularity, setGranularity] = useState<'Daily' | 'Weekly' | 'Monthly'>('Weekly');
  const [trendLevel, setTrendLevel] = useState<'Day' | 'Month' | 'Year'>('Month');
  const [yoyOverlay, setYoyOverlay] = useState(false);
  const [topN, setTopN] = useState(10);

  // Pivot configuration state
  const [pivotRows, setPivotRows] = useState<string[]>(['Product ID', 'Location ID']);
  const [pivotCol, setPivotCol] = useState<string>('None');
  const [pivotAggs, setPivotAggs] = useState<string[]>(['Sum', 'Average', 'Min', 'Max']);

  const [activeTab, setActiveTab] = useState<string>('trend');
  const [analytics, setAnalytics] = useState<ActualsAnalyticsResponse | null>(null);
  const [analyticsError, setAnalyticsError] = useState<string | null>(null);
  const [isLoadingAnalytics, setIsLoadingAnalytics] = useState(false);
  const [isExportingPivot, setIsExportingPivot] = useState(false);

  // Initialize filters cleanly whenever a new dataset is loaded
  useEffect(() => {
    if (!summary) {
      setAnalytics(null);
      setLoadedFileSignature(null);
      if (uploadStatus === 'done') {
        setUploadStatus('idle');
      }
      return;
    }
    setUploadStatus((prev) => (prev === 'processing' ? prev : 'done'));
    setSelectedProducts(summary.products);
    setSelectedLocations(summary.locations);
    setStartDate(summary.min_date);
    setEndDate(summary.max_date);
    const freq = summary.planning_frequency || 'Weekly';
    setGranularity(freq);
    setTrendLevel(freq === 'Daily' ? 'Day' : 'Month');
  }, [summary?.session_id, summary?.filename, summary?.min_date, summary?.max_date]);

  // Fetch analytics on filter changes
  useEffect(() => {
    if (!summary) return;
    let cancelled = false;

    const load = async () => {
      setIsLoadingAnalytics(true);
      setAnalyticsError(null);
      try {
        const res = await fetchActualsAnalytics({
          session_id: summary.session_id,
          products: selectedProducts,
          locations: selectedLocations,
          start_date: startDate || null,
          end_date: endDate || null,
          granularity,
          trend_level: trendLevel,
          yoy_overlay: yoyOverlay,
          top_n: topN,
          pivot_rows: pivotRows.length ? pivotRows : ['Product ID'],
          pivot_col: pivotCol === 'None' ? null : pivotCol,
          pivot_value: 'Actual Quantity',
          pivot_aggs: pivotAggs.length ? pivotAggs : ['Sum'],
        });
        if (!cancelled) {
          setAnalytics(res);
        }
      } catch (err) {
        if (!cancelled) {
          setAnalyticsError(err instanceof Error ? err.message : 'Failed to compute analytics.');
        }
      } finally {
        if (!cancelled) setIsLoadingAnalytics(false);
      }
    };

    load();
    return () => {
      cancelled = true;
    };
  }, [
    summary?.session_id,
    selectedProducts,
    selectedLocations,
    startDate,
    endDate,
    granularity,
    trendLevel,
    yoyOverlay,
    topN,
    pivotRows,
    pivotCol,
    pivotAggs,
  ]);

  const clearWorksheetPickerState = () => {
    setPendingFile(null);
    setPendingFileHash(null);
    setSheetOptions([]);
    setSelectedSheet('');
  };

  const resetFileUploader = () => {
    setFileInputKey((k) => k + 1);
  };

  const handleCancelUpload = () => {
    uploadLockRef.current = false;
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
    }
    clearWorksheetPickerState();
    setSafetyNet(null);
    setSafetyOverrides({});
    setActiveFileInfo(null);
    setUploadError(null);
    setUploadPct(0);
    setUploadStep('Reading file');
    setUploadStatus(summary ? 'done' : 'idle');
    resetFileUploader();
  };

  const handleUploadFailure = (
    err: unknown,
    file: File,
    fileHash: string,
    sheetName: string | null,
  ) => {
    uploadLockRef.current = false;
    clearWorksheetPickerState();
    resetFileUploader();
    setActiveFileInfo(null);
    if (err instanceof DOMException && err.name === 'AbortError') {
      setUploadStatus(summary ? 'done' : 'idle');
      return;
    }
    setUploadStatus('error');
    if (err instanceof UploadMissingColumnsError) {
      setUploadError(err.message);
      const defaults: Record<string, string> = {};
      for (const f of err.missingFields) {
        if (err.availableColumns.length > 0) {
          defaults[f.key] = err.availableColumns[0];
        }
      }
      setSafetyOverrides(defaults);
      setSafetyNet({
        file,
        fileHash,
        sheetName,
        missingFields: err.missingFields,
        availableColumns: err.availableColumns,
      });
    } else {
      setSafetyNet(null);
      setSafetyOverrides({});
      setUploadError(err instanceof Error ? err.message : 'Could not process uploaded file.');
    }
  };

  const runUploadWithProgress = async (
    file: File,
    fileHash: string,
    sheetName: string | null,
    manualOverrides?: Record<string, string>,
  ) => {
    const signature = `${fileHash}::${sheetName || ''}`;
    if (summary && loadedFileSignature === signature && !manualOverrides) {
      uploadLockRef.current = false;
      clearWorksheetPickerState();
      resetFileUploader();
      setUploadStatus('done');
      return;
    }

    const controller = new AbortController();
    abortControllerRef.current = controller;
    const uploadId = `up-${Date.now()}-${Math.random().toString(16).slice(2, 8)}`;

    setUploadStatus('processing');
    setActiveFileInfo({ name: file.name, size: file.size });
    setUploadStep('Reading file');
    setUploadPct(0);
    setUploadError(null);

    const pollTimer = window.setInterval(() => {
      if (controller.signal.aborted) return;
      void fetchUploadProgress(uploadId, controller.signal)
        .then((prog) => {
          if (prog.step && prog.step !== 'Error') {
            setUploadStep(prog.step);
          }
          if (typeof prog.progress === 'number') {
            setUploadPct(prog.progress);
          }
        })
        .catch(() => { });
    }, 250);

    let succeeded = false;
    try {
      const nextSummary = await uploadActualsFile(
        file,
        sheetName,
        summary?.session_id,
        manualOverrides,
        uploadId,
        controller.signal,
      );
      succeeded = true;
      setUploadStep('Finalizing');
      setUploadPct(100);
      setLoadedFileSignature(signature);
      setSafetyNet(null);
      setSafetyOverrides({});
      clearWorksheetPickerState();
      resetFileUploader();
      setUploadStatus('done');
      uploadLockRef.current = false;
      onSessionUpdated(nextSummary);
    } catch (err) {
      handleUploadFailure(err, file, fileHash, sheetName);
    } finally {
      uploadLockRef.current = false;
      window.clearInterval(pollTimer);
      if (abortControllerRef.current === controller) {
        abortControllerRef.current = null;
      }
      setActiveFileInfo(null);
      if (!succeeded && !controller.signal.aborted) {
        setUploadStatus((prev) => (prev === 'processing' ? 'error' : prev));
      }
    }
  };

  const handleFilesSelected = async (fileList: FileList | null) => {
    if (!fileList || fileList.length === 0) return;
    if (fileList.length > 1) {
      resetFileUploader();
      setUploadStatus('error');
      setUploadError('Only one file can be uploaded at a time. Please select a single CSV or XLSX file.');
      return;
    }
    await handleFileChosen(fileList[0]);
  };

  const handleFileChosen = async (file: File) => {
    if (uploadLockRef.current || isUploaderLocked) return;
    uploadLockRef.current = true;

    setUploadError(null);
    setSafetyNet(null);
    setSafetyOverrides({});
    clearWorksheetPickerState();

    const lower = file.name.toLowerCase();
    if (!lower.endsWith('.csv') && !lower.endsWith('.xlsx')) {
      uploadLockRef.current = false;
      resetFileUploader();
      setUploadStatus('error');
      setUploadError('Unsupported file type. Please upload a .csv or .xlsx file.');
      return;
    }

    const fileHash = await computeFileHash(file);
    if (summary && loadedFileSignature === `${fileHash}::`) {
      uploadLockRef.current = false;
      resetFileUploader();
      setUploadStatus('done');
      return;
    }

    if (lower.endsWith('.xlsx')) {
      const controller = new AbortController();
      abortControllerRef.current = controller;
      setUploadStatus('processing');
      setActiveFileInfo({ name: file.name, size: file.size });
      setUploadStep('Reading file');
      setUploadPct(0);
      try {
        const sheets = await inspectExcelSheets(file, controller.signal);
        if (sheets.length > 1) {
          setPendingFile(file);
          setPendingFileHash(fileHash);
          setSheetOptions(sheets);
          setSelectedSheet(sheets[0]);
          setActiveFileInfo(null);
          setUploadStatus(summary ? 'done' : 'idle');
          abortControllerRef.current = null;
          uploadLockRef.current = false;
          return;
        }
      } catch (err) {
        if (abortControllerRef.current === controller) {
          abortControllerRef.current = null;
        }
        handleUploadFailure(err, file, fileHash, null);
        return;
      }
    }

    await runUploadWithProgress(file, fileHash, null);
  };

  const handleUploadSelectedSheet = async () => {
    if (!pendingFile || uploadLockRef.current || isProcessing) return;
    uploadLockRef.current = true;
    const fileToUpload = pendingFile;
    const hashToUpload = pendingFileHash || (await computeFileHash(fileToUpload));
    const sheetToUpload = selectedSheet || null;
    await runUploadWithProgress(fileToUpload, hashToUpload, sheetToUpload);
  };

  const handleSafetyNetContinue = async () => {
    if (!safetyNet || uploadLockRef.current || isProcessing) return;
    uploadLockRef.current = true;
    await runUploadWithProgress(
      safetyNet.file,
      safetyNet.fileHash,
      safetyNet.sheetName,
      safetyOverrides,
    );
  };

  const renderInlineProgressCard = () => {
    const currentIdx = Math.max(
      0,
      UPLOAD_STEPS.indexOf(uploadStep as (typeof UPLOAD_STEPS)[number]),
    );
    const isDeterminate = uploadPct > 0;
    return (
      <div className="fc-upload-progress-card" role="status" aria-live="polite">
        <div className="fc-upload-filename">
          {activeFileInfo
            ? `${activeFileInfo.name} · ${formatFileSize(activeFileInfo.size)}`
            : 'Processing uploaded dataset…'}
        </div>

        <div className="fc-upload-bar-track" aria-label="Upload progress">
          {isDeterminate ? (
            <div className="fc-upload-bar-fill" style={{ width: `${Math.min(100, uploadPct)}%` }} />
          ) : (
            <div className="fc-upload-bar-indeterminate" />
          )}
        </div>

        <div className="fc-upload-steps">
          {UPLOAD_STEPS.map((stepName, idx) => {
            const isDone = idx < currentIdx;
            const isActive = idx === currentIdx;
            const cls = isDone
              ? 'fc-upload-step fc-upload-step-done'
              : isActive
                ? 'fc-upload-step fc-upload-step-active'
                : 'fc-upload-step fc-upload-step-pending';
            return (
              <span key={stepName} className={cls}>
                {isDone ? (
                  <Check size={13} color="var(--fc-success)" />
                ) : isActive ? (
                  <span className="fc-upload-spinner" aria-hidden="true" />
                ) : null}
                <span>{stepName}</span>
                {idx < UPLOAD_STEPS.length - 1 ? <span style={{ color: 'var(--fc-border-strong)' }}>→</span> : null}
              </span>
            );
          })}
        </div>

        <Button
          label="Cancel"
          variant="ghost"
          size="sm"
          onClick={handleCancelUpload}
        />
      </div>
    );
  };

  const handlePivotDownload = async () => {
    if (!summary) return;
    setIsExportingPivot(true);
    try {
      await downloadPivotExcel({
        session_id: summary.session_id,
        products: selectedProducts,
        locations: selectedLocations,
        start_date: startDate || null,
        end_date: endDate || null,
        granularity,
        trend_level: trendLevel,
        yoy_overlay: yoyOverlay,
        top_n: topN,
        pivot_rows: pivotRows.length ? pivotRows : ['Product ID'],
        pivot_col: pivotCol === 'None' ? null : pivotCol,
        pivot_value: 'Actual Quantity',
        pivot_aggs: pivotAggs.length ? pivotAggs : ['Sum'],
      });
    } catch (err) {
      setAnalyticsError(err instanceof Error ? err.message : 'Excel export failed.');
    } finally {
      setIsExportingPivot(false);
    }
  };

  // Build Plotly traces for Trend Tab
  const trendChartSpec = useMemo(() => {
    const theme = getThemeTokens();
    const series = analytics?.trend_series ?? [];
    const effectiveLevel = analytics?.trend_level ?? trendLevel;
    const x = series.map((r) => r.Period);
    const y = series.map((r) => r['Actual Quantity']);

    const titleMap: Record<'Day' | 'Month' | 'Year', string> = {
      Day: 'Daily sales trend',
      Month: 'Monthly sales trend',
      Year: 'Yearly sales trend',
    };

    const tickFormatMap: Record<'Day' | 'Month' | 'Year', string> = {
      Day: '%d %b %Y',
      Month: '%b %Y',
      Year: '%Y',
    };

    const useBarsForYear = effectiveLevel === 'Year' && x.length < 4;

    const traces: Data[] = useBarsForYear
      ? [
        {
          type: 'bar',
          name: 'Actual Sales',
          x,
          y,
          customdata: y.map((v) => formatCompactNumber(v)),
          marker: { color: theme.chartActual },
          hovertemplate:
            `<b style="color:${theme.textPrimary}">%{customdata}</b> <span style="color:${theme.textSecondary}">units</span><extra>Actual Sales</extra>`,
        },
      ]
      : [
        {
          type: 'scatter',
          mode: 'lines+markers',
          name: 'Actual Sales',
          x,
          y,
          customdata: y.map((v) => formatCompactNumber(v)),
          fill: 'tozeroy',
          fillcolor: theme.chartBand,
          line: { color: theme.chartActual, width: 2.5 },
          marker: { color: theme.accent, size: 5.5 },
          hovertemplate:
            `<b style="color:${theme.textPrimary}">%{customdata}</b> <span style="color:${theme.textSecondary}">units</span><extra>Actual Sales</extra>`,
        },
      ];

    if (yoyOverlay && effectiveLevel !== 'Year' && (analytics?.yoy_series?.length ?? 0) > 0) {
      const yoy = analytics!.yoy_series!;
      traces.push({
        type: 'scatter',
        mode: 'lines',
        name: 'Prior Year',
        x: yoy.map((r) => r.Period),
        y: yoy.map((r) => r['Actual Quantity']),
        customdata: yoy.map((r) => formatCompactNumber(r['Actual Quantity'])),
        line: { color: theme.chartOther, width: 1.8, dash: 'dot' },
        hovertemplate:
          `<b style="color:${theme.textPrimary}">%{customdata}</b> <span style="color:${theme.textSecondary}">units</span><extra>Prior Year (YoY)</extra>`,
      });
    }

    if (!useBarsForYear) {
      const { peaks, lows } = findCompleteYearExtrema(series, effectiveLevel);
      if (peaks.length > 0) {
        traces.push({
          type: 'scatter',
          mode: 'text+markers',
          name: 'Year Peak',
          x: peaks.map((p) => p.x),
          y: peaks.map((p) => p.y),
          text: peaks.map((p) => p.text),
          textposition: 'top center',
          textfont: { color: theme.success, size: 11 },
          marker: {
            symbol: 'triangle-up',
            size: 10,
            color: theme.success,
            line: { color: theme.bgSurface, width: 1 },
          },
          cliponaxis: false,
          hoverinfo: 'skip',
        });
      }
      if (lows.length > 0) {
        traces.push({
          type: 'scatter',
          mode: 'text+markers',
          name: 'Year Low',
          x: lows.map((p) => p.x),
          y: lows.map((p) => p.y),
          text: lows.map((p) => p.text),
          textposition: 'bottom center',
          textfont: { color: theme.warning, size: 11 },
          marker: {
            symbol: 'triangle-down',
            size: 10,
            color: theme.warning,
            line: { color: theme.bgSurface, width: 1 },
          },
          cliponaxis: false,
          hoverinfo: 'skip',
        });
      }
    }

    const layout: Partial<Layout> = {
      xaxis: {
        title: { text: 'Period' },
        tickformat: tickFormatMap[effectiveLevel],
        dtick: effectiveLevel === 'Year' ? 'M12' : undefined,
        rangeslider: { visible: false },
        gridcolor: theme.chartGrid,
      },
      yaxis: {
        title: { text: 'Quantity' },
        gridcolor: theme.chartGrid,
      },
      hovermode: 'x unified',
    };

    return { title: titleMap[effectiveLevel], traces, layout };
  }, [analytics, trendLevel, yoyOverlay]);

  const topProductsSpec = useMemo(() => {
    const theme = getThemeTokens();
    const rows = analytics?.top_products ?? [];
    const data: Data[] = [
      {
        type: 'bar',
        orientation: 'h',
        x: rows.map((r) => r['Actual Quantity']),
        y: rows.map((r) => r['Product ID']),
        marker: { color: theme.chartActual },
        hovertemplate:
          `<b style="color:${theme.textPrimary}">%{y}</b><br><span style="color:${theme.textSecondary}">Volume:</span> <b style="color:${theme.textPrimary}">%{x:,.0f}</b> <span style="color:${theme.textSecondary}">units</span><extra></extra>`,
      },
    ];
    const layout: Partial<Layout> = {
      title: { text: `Top ${topN} products` },
      margin: { l: 88 },
      xaxis: { title: { text: 'Quantity' } },
    };
    return { data, layout };
  }, [analytics?.top_products, topN]);

  const topLocationsSpec = useMemo(() => {
    const theme = getThemeTokens();
    const rows = analytics?.top_locations ?? [];
    const data: Data[] = [
      {
        type: 'bar',
        orientation: 'h',
        x: rows.map((r) => r['Actual Quantity']),
        y: rows.map((r) => r['Location ID']),
        marker: { color: theme.accent },
        hovertemplate:
          `<b style="color:${theme.textPrimary}">%{y}</b><br><span style="color:${theme.textSecondary}">Volume:</span> <b style="color:${theme.textPrimary}">%{x:,.0f}</b> <span style="color:${theme.textSecondary}">units</span><extra></extra>`,
      },
    ];
    const layout: Partial<Layout> = {
      title: { text: `Top ${topN} locations` },
      margin: { l: 88 },
      xaxis: { title: { text: 'Quantity' } },
    };
    return { data, layout };
  }, [analytics?.top_locations, topN]);

  const heatmapSpec = useMemo(() => {
    const theme = getThemeTokens();
    const hm = analytics?.heatmap;
    if (!hm || hm.years.length === 0) return null;
    const data: Data[] = [
      {
        type: 'heatmap',
        x: hm.months,
        y: hm.years,
        z: hm.z,
        colorscale: [
          [0, theme.bgPage],
          [0.35, theme.bgSelected],
          [1, theme.accent],
        ],
        hovertemplate:
          `<b style="color:${theme.textPrimary}">%{x} %{y}</b><br><span style="color:${theme.textSecondary}">Volume:</span> <b style="color:${theme.textPrimary}">%{z:,.0f}</b> <span style="color:${theme.textSecondary}">units</span><extra></extra>`,
      },
    ];
    const layout: Partial<Layout> = {
      title: { text: 'Monthly seasonality' },
      margin: { l: 56 },
      xaxis: { title: { text: 'Month' } },
      yaxis: { title: { text: 'Year' }, type: 'category' },
    };
    return { data, layout };
  }, [analytics?.heatmap]);

  const isDayDisabled = granularity === 'Weekly' || granularity === 'Monthly';

  const pivotColumns = useMemo(() => {
    const cols = analytics?.pivot?.columns ?? [];
    return cols.map((col) => ({
      key: col,
      header: col,
      align: (['Sum', 'Average', 'Min', 'Max', 'Periods'].some((k) => col.includes(k))
        ? 'end'
        : 'start') as 'start' | 'end',
      renderCell: (row: Record<string, any>) => {
        const val = row[col];
        if (typeof val === 'number') {
          return (
            <Text type="body" size="sm" hasTabularNumbers>
              {formatQuantity(val)}
            </Text>
          );
        }
        return <Text type="body" size="sm">{String(val ?? '—')}</Text>;
      },
    }));
  }, [analytics?.pivot?.columns]);

  const pivotTableRows = useMemo((): Array<Record<string, any>> => {
    return (analytics?.pivot?.rows ?? []).map((r, idx) => ({ ...r, __rowId: String(idx) }));
  }, [analytics?.pivot?.rows]);

  return (
    <VStack gap={4} className="fc-page-container">
      <VStack gap={1}>
        <Heading level={1} weight="bold">
          Actuals analysis
        </Heading>
        <Text type="supporting" size="sm" color="secondary">
          Upload sales history, review trends, and inspect product and location totals.
        </Text>
        <Divider />
      </VStack>

      <input
        key={fileInputKey}
        ref={fileInputRef}
        type="file"
        accept=".csv,.xlsx"
        disabled={isUploaderLocked}
        className="fc-hidden-input"
        onChange={(e) => {
          if (!isUploaderLocked) {
            void handleFilesSelected(e.target.files);
          }
          e.target.value = '';
        }}
      />

      {uploadError ? (
        <Banner status="error" title="Upload failed" description={uploadError} />
      ) : null}

      {/* Smart inline safety net: ONLY missing required field dropdown(s) + Continue */}
      {safetyNet && safetyNet.missingFields.length > 0 ? (
        <Card padding={4} elevation="low">
          <VStack gap={3}>
            <Text type="body" weight="semibold">
              Select the missing required column{safetyNet.missingFields.length > 1 ? 's' : ''} to continue
            </Text>
            <HStack gap={3} vAlign="end" wrap="wrap">
              {safetyNet.missingFields.map((field) => (
                <Selector
                  key={field.key}
                  label={field.label}
                  value={safetyOverrides[field.key] || ''}
                  onChange={(val) =>
                    setSafetyOverrides((prev) => ({ ...prev, [field.key]: val }))
                  }
                  options={safetyNet.availableColumns.map((col) => ({
                    value: col,
                    label: col,
                  }))}
                  width={240}
                />
              ))}
              <Button
                label="Continue"
                variant="primary"
                isLoading={isProcessing}
                isDisabled={isProcessing || safetyNet.missingFields.some((f) => !safetyOverrides[f.key])}
                onClick={handleSafetyNetContinue}
              />
              <Button
                label="Cancel"
                variant="secondary"
                isDisabled={isProcessing}
                onClick={() => {
                  setSafetyNet(null);
                  setSafetyOverrides({});
                  setUploadError(null);
                  setUploadStatus(summary ? 'done' : 'idle');
                }}
              />
            </HStack>
          </VStack>
        </Card>
      ) : null}

      {/* Multi-sheet Excel selector when an xlsx workbook has multiple sheets */}
      {pendingFile && sheetOptions.length > 1 ? (
        <Card padding={4}>
          <VStack gap={3}>
            <HStack gap={2} vAlign="center">
              <FileSpreadsheet size={18} />
              <Heading level={3} weight="semibold">
                Select worksheet ({pendingFile.name})
              </Heading>
            </HStack>
            <HStack gap={3} vAlign="end" wrap="wrap">
              <Selector
                label="Worksheet"
                value={selectedSheet}
                isDisabled={isProcessing}
                onChange={(v) => setSelectedSheet(v)}
                options={sheetOptions.map((s) => ({ value: s, label: s }))}
                width={320}
              />
              <Button
                label="Load worksheet"
                variant="primary"
                isLoading={isProcessing}
                isDisabled={isProcessing}
                onClick={handleUploadSelectedSheet}
              />
              <Button
                label="Cancel"
                variant="secondary"
                isDisabled={isProcessing}
                onClick={clearWorksheetPickerState}
              />
            </HStack>
          </VStack>
        </Card>
      ) : null}

      {/* STATE 1: NO DATA LOADED */}
      {!summary ? (
        <VStack gap={4} className="fc-empty-center" paddingBlockStart={2}>
          <Card padding={5}>
            <VStack gap={4}>
              <VStack gap={1}>
                <Heading level={3} weight="semibold">
                  Upload historical sales
                </Heading>
                <Text type="supporting" color="secondary">
                  Date, Product ID, Location, and Quantity columns are matched automatically.
                </Text>
              </VStack>

              {isProcessing ? (
                renderInlineProgressCard()
              ) : (
                <div
                  className="fc-dropzone"
                  data-drag-active={isDragging}
                  data-disabled={isUploaderLocked}
                  aria-disabled={isUploaderLocked}
                  role="button"
                  tabIndex={isUploaderLocked ? -1 : 0}
                  onClick={() => {
                    if (!isUploaderLocked) fileInputRef.current?.click();
                  }}
                  onKeyDown={(e) => {
                    if (!isUploaderLocked && (e.key === 'Enter' || e.key === ' ')) {
                      e.preventDefault();
                      fileInputRef.current?.click();
                    }
                  }}
                  onDragOver={(e) => {
                    e.preventDefault();
                    if (!isUploaderLocked) setIsDragging(true);
                  }}
                  onDragLeave={() => setIsDragging(false)}
                  onDrop={(e) => {
                    e.preventDefault();
                    setIsDragging(false);
                    if (isUploaderLocked) return;
                    void handleFilesSelected(e.dataTransfer.files);
                  }}
                >
                  <UploadCloud size={32} color="var(--color-accent)" />
                  <Text type="body" weight="semibold">
                    Drop one file here or click to browse
                  </Text>
                  <Text type="supporting" size="sm" color="secondary">
                    Single CSV or XLSX file · up to 200MB
                  </Text>
                </div>
              )}
            </VStack>
          </Card>
        </VStack>
      ) : (
        /* STATE 2: DATA LOADED */
        <VStack gap={4}>
          {isProcessing ? renderInlineProgressCard() : null}
          {/* Compact merged file bar + filter panel */}
          <Card padding={3}>
            <div className="fc-file-filter-header">
              <HStack gap={2} vAlign="center" wrap="wrap">
                <FileSpreadsheet size={16} color="var(--color-accent)" />
                <Text type="body" size="sm" weight="semibold">
                  {summary.filename}
                  {summary.sheet_name ? ` (${summary.sheet_name})` : ''}
                </Text>
                <Text type="supporting" size="xsm" color="secondary" hasTabularNumbers>
                  · {formatCount(summary.raw_rows)} rows · {summary.planning_frequency} ·{' '}
                  {summary.min_date} to {summary.max_date}
                </Text>
              </HStack>
              <Button
                label="Replace file"
                variant="secondary"
                size="sm"
                icon={<UploadCloud size={14} />}
                isLoading={isProcessing}
                isDisabled={isUploaderLocked}
                onClick={() => {
                  if (!isUploaderLocked) fileInputRef.current?.click();
                }}
              />
            </div>
            <div className="fc-filter-grid">
              <MultiSelector
                label="Products"
                options={summary.products.map((p) => ({ value: p, label: p }))}
                value={selectedProducts}
                onChange={setSelectedProducts}
                hasSelectAll
                hasSearch
                triggerDisplay="count"
                width="100%"
              />
              <MultiSelector
                label="Locations"
                options={summary.locations.map((l) => ({ value: l, label: l }))}
                value={selectedLocations}
                onChange={setSelectedLocations}
                hasSelectAll
                hasSearch
                triggerDisplay="count"
                width="100%"
              />
              <DateInput
                label="Start date"
                value={asIsoDate(startDate)}
                min={asIsoDate(summary.min_date)}
                max={asIsoDate(summary.max_date)}
                onChange={(val) => setStartDate(val || summary.min_date)}
                width="100%"
              />
              <DateInput
                label="End date"
                value={asIsoDate(endDate)}
                min={asIsoDate(summary.min_date)}
                max={asIsoDate(summary.max_date)}
                onChange={(val) => setEndDate(val || summary.max_date)}
                width="100%"
              />
              <Selector
                label="Granularity"
                value={granularity}
                onChange={(val) => {
                  const next = val as 'Daily' | 'Weekly' | 'Monthly';
                  setGranularity(next);
                  if ((next === 'Weekly' || next === 'Monthly') && trendLevel === 'Day') {
                    setTrendLevel('Month');
                  }
                }}
                options={[
                  { value: 'Daily', label: 'Daily' },
                  { value: 'Weekly', label: 'Weekly' },
                  { value: 'Monthly', label: 'Monthly' },
                ]}
                width="100%"
              />
            </div>
          </Card>

          {analyticsError ? (
            <Banner status="error" title="Analytics error" description={analyticsError} />
          ) : null}

          {analytics?.empty ? (
            <EmptyState
              title="No matching sales"
              description="Widen the date range or select more products and locations."
              actions={
                <Button
                  label="Reset filters"
                  variant="secondary"
                  onClick={() => {
                    setSelectedProducts(summary.products);
                    setSelectedLocations(summary.locations);
                    setStartDate(summary.min_date);
                    setEndDate(summary.max_date);
                  }}
                />
              }
            />
          ) : analytics?.kpis ? (
            <>
              {/* KPI row (4 cards: Total Volume, Avg Monthly, SKUs & Locations, YoY Growth) */}
              <div className="fc-kpi-grid">
                <KpiCard
                  label="Total volume"
                  value={formatQuantity(analytics.kpis.total_volume)}
                  sublabel="Selected range"
                />
                <KpiCard
                  label="Avg monthly volume"
                  value={formatQuantity(analytics.kpis.avg_monthly_volume)}
                  sublabel={`Across ${formatCount(analytics.kpis.months_count)} months`}
                />
                <KpiCard
                  label="Active SKUs & locations"
                  value={
                    <span className="fc-kpi-split">
                      <span>{formatCount(analytics.kpis.active_skus)}</span>
                      <span className="fc-kpi-split-unit">SKUs</span>
                      <span className="fc-kpi-split-sep">·</span>
                      <span>{formatCount(analytics.kpis.locations)}</span>
                      <span className="fc-kpi-split-unit">Locations</span>
                    </span>
                  }
                  sublabel="In current filter"
                />
                <KpiCard
                  label="YoY growth"
                  value={
                    analytics.kpis.yoy_growth_pct === null
                      ? 'N/A'
                      : analytics.kpis.yoy_growth_pct >= 0
                        ? `▲ +${analytics.kpis.yoy_growth_pct.toFixed(1)}%`
                        : `▼ ${analytics.kpis.yoy_growth_pct.toFixed(1)}%`
                  }
                  valueTone={
                    analytics.kpis.yoy_growth_pct === null
                      ? 'muted'
                      : analytics.kpis.yoy_growth_pct >= 0
                        ? 'positive'
                        : 'negative'
                  }
                  sublabel={formatYoYComparedPeriods(
                    analytics.kpis.yoy_label,
                    analytics.trend_series,
                    startDate,
                    endDate,
                  )}
                />
              </div>

              {/* Analysis tabs */}
              <Card padding={4}>
                <VStack gap={3}>
                  <TabList value={activeTab} onChange={setActiveTab} hasDivider>
                    <Tab value="trend" label="Trend" />
                    <Tab value="breakdown" label="Breakdown" />
                    <Tab value="pivot" label="Pivot table" />
                  </TabList>

                  {activeTab === 'trend' ? (
                    <VStack gap={2}>
                      <HStack hAlign="between" vAlign="center" wrap="wrap" gap={3}>
                        <HStack gap={2} vAlign="center" wrap="wrap">
                          <Heading level={3} weight="semibold">
                            {trendChartSpec.title}
                          </Heading>
                          {isLoadingAnalytics ? (
                            <Text type="supporting" size="xsm" color="secondary">
                              Updating…
                            </Text>
                          ) : null}
                        </HStack>

                        <HStack gap={3} vAlign="center" wrap="wrap">
                          <CheckboxInput
                            label="Overlay prior year"
                            value={yoyOverlay}
                            isDisabled={trendLevel === 'Year'}
                            onChange={setYoyOverlay}
                          />

                          <SegmentedControl
                            label="Chart time granularity"
                            value={trendLevel}
                            size="sm"
                            onChange={(val) => setTrendLevel(val as 'Day' | 'Month' | 'Year')}
                          >
                            <Tooltip
                              isEnabled={isDayDisabled}
                              placement="above"
                              focusTrigger="always"
                              content={
                                granularity === 'Monthly'
                                  ? 'Day view is unavailable because data is aggregated monthly.'
                                  : 'Day view is unavailable because data is aggregated weekly.'
                              }
                            >
                              <SegmentedControlItem
                                value="Day"
                                label="Day"
                                icon={<Calendar size={14} />}
                                isDisabled={isDayDisabled}
                              />
                            </Tooltip>
                            <SegmentedControlItem
                              value="Month"
                              label="Month"
                              icon={<CalendarDays size={14} />}
                            />
                            <SegmentedControlItem
                              value="Year"
                              label="Year"
                              icon={<CalendarRange size={14} />}
                            />
                          </SegmentedControl>
                        </HStack>
                      </HStack>

                      <PlotlyChart
                        data={trendChartSpec.traces}
                        layout={trendChartSpec.layout}
                        height={355}
                      />
                    </VStack>
                  ) : null}

                  {activeTab === 'breakdown' ? (
                    <VStack gap={3}>
                      <HStack hAlign="between" vAlign="center" wrap="wrap">
                        <Slider
                          label={`Top N entities (${topN})`}
                          value={topN}
                          min={3}
                          max={20}
                          step={1}
                          onChange={(val: number | [number, number]) =>
                            setTopN(Array.isArray(val) ? val[0] : val)
                          }
                          width={280}
                        />
                      </HStack>
                      <div className="fc-chart-pair-grid">
                        <PlotlyChart
                          data={topProductsSpec.data}
                          layout={topProductsSpec.layout}
                          height={320}
                        />
                        <PlotlyChart
                          data={topLocationsSpec.data}
                          layout={topLocationsSpec.layout}
                          height={320}
                        />
                      </div>
                      {heatmapSpec ? (
                        <PlotlyChart
                          data={heatmapSpec.data}
                          layout={heatmapSpec.layout}
                          height={290}
                        />
                      ) : null}
                    </VStack>
                  ) : null}

                  {activeTab === 'pivot' ? (
                    <VStack gap={4}>
                      <Grid columns={{ minWidth: 200 }} gap={3} align="end">
                        <MultiSelector
                          label="Row dimensions"
                          options={[
                            { value: 'Product ID', label: 'Product ID' },
                            { value: 'Location ID', label: 'Location ID' },
                            { value: 'Year', label: 'Year' },
                            { value: 'Quarter', label: 'Quarter' },
                            { value: 'Month', label: 'Month' },
                            { value: 'Period', label: 'Period' },
                          ]}
                          value={pivotRows}
                          onChange={(v) => setPivotRows(v.length ? v : ['Product ID'])}
                          width="100%"
                        />
                        <Selector
                          label="Column dimension"
                          value={pivotCol}
                          onChange={setPivotCol}
                          options={[
                            { value: 'None', label: 'None (flat)' },
                            { value: 'Location ID', label: 'Location ID' },
                            { value: 'Year', label: 'Year' },
                            { value: 'Month', label: 'Month' },
                          ]}
                          width="100%"
                        />
                        <MultiSelector
                          label="Aggregations"
                          options={[
                            { value: 'Sum', label: 'Sum' },
                            { value: 'Average', label: 'Average' },
                            { value: 'Min', label: 'Min' },
                            { value: 'Max', label: 'Max' },
                          ]}
                          value={pivotAggs}
                          onChange={(v) => setPivotAggs(v.length ? v : ['Sum'])}
                          width="100%"
                        />
                        <Button
                          label="Export Excel"
                          variant="secondary"
                          size="sm"
                          icon={<Download size={14} />}
                          isLoading={isExportingPivot}
                          onClick={handlePivotDownload}
                        />
                      </Grid>

                      <div className="fc-frozen-table">
                        <Table
                          data={pivotTableRows}
                          columns={pivotColumns}
                          idKey="__rowId"
                          density="compact"
                          isStriped
                          hasHover
                        />
                      </div>
                    </VStack>
                  ) : null}
                </VStack>
              </Card>
            </>
          ) : null}

          {/* Bottom stage action bar */}
          <HStack hAlign="between" vAlign="center" wrap="wrap" gap={3}>
            <Button
              label="Reset data"
              variant="secondary"
              icon={<RotateCcw size={15} />}
              onClick={onResetWorkflow}
            />
            <Button
              label="Continue to data validation"
              variant="primary"
              endContent={<ArrowRight size={15} />}
              onClick={onContinueToValidation}
            />
          </HStack>
        </VStack>
      )}
    </VStack>
  );
}
