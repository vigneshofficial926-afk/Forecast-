import { useLayoutEffect, useMemo, useRef, useState } from 'react';
import { Button } from '@astryxdesign/core/Button';
import { EmptyState } from '@astryxdesign/core/EmptyState';
import { Heading } from '@astryxdesign/core/Heading';
import { HStack } from '@astryxdesign/core/HStack';
import { Text } from '@astryxdesign/core/Text';
import { TextInput } from '@astryxdesign/core/TextInput';
import { VStack } from '@astryxdesign/core/VStack';
import { Download, Pencil, Search, Star } from 'lucide-react';

interface ForecastWorkbenchCardProps {
  rows: Array<Record<string, any>>;
  isExporting: boolean;
  onExportExcel: () => void;
}

interface WorkbenchColumnDef {
  key: string;
  shortLabel: string;
  fullLabel: string;
  minWidth: number;
  kind: 'id1' | 'id2' | 'actual' | 'model' | 'best_fc' | 'manual_fc' | 'selected_fc' | 'sel_model' | 'best_model' | 'eligibility';
  group: 'series' | 'actuals' | 'models' | 'results' | 'choice';
}

const WORKBENCH_COLUMNS: WorkbenchColumnDef[] = [
  { key: 'Product ID', shortLabel: 'Product ID', fullLabel: 'Product ID', minWidth: 120, kind: 'id1', group: 'series' },
  { key: 'Location ID', shortLabel: 'Location ID', fullLabel: 'Location ID', minWidth: 120, kind: 'id2', group: 'series' },
  { key: 'Historical Actual', shortLabel: 'Hist. Actual', fullLabel: 'Historical Actual', minWidth: 124, kind: 'actual', group: 'actuals' },
  { key: 'Naive Forecast', shortLabel: 'Naive', fullLabel: 'Naive Forecast', minWidth: 108, kind: 'model', group: 'models' },
  { key: 'Seasonal Naive Forecast', shortLabel: 'Seasonal Naive', fullLabel: 'Seasonal Naive Forecast', minWidth: 132, kind: 'model', group: 'models' },
  { key: 'Moving Average Forecast', shortLabel: 'Moving Avg', fullLabel: 'Moving Average Forecast', minWidth: 118, kind: 'model', group: 'models' },
  { key: 'Weighted Moving Average Forecast', shortLabel: 'Weighted MA', fullLabel: 'Weighted Moving Average Forecast', minWidth: 126, kind: 'model', group: 'models' },
  { key: 'Exponential Smoothing Forecast', shortLabel: 'Exp. Smoothing', fullLabel: 'Exponential Smoothing Forecast', minWidth: 136, kind: 'model', group: 'models' },
  { key: 'Holt Forecast', shortLabel: 'Holt', fullLabel: "Holt's Linear Trend Forecast", minWidth: 104, kind: 'model', group: 'models' },
  { key: 'Holt-Winters Forecast', shortLabel: 'Holt-Winters', fullLabel: 'Holt-Winters Exponential Smoothing Forecast', minWidth: 124, kind: 'model', group: 'models' },
  { key: 'Linear Regression Forecast', shortLabel: 'Linear Reg.', fullLabel: 'Linear Regression Forecast', minWidth: 118, kind: 'model', group: 'models' },
  { key: 'Croston Forecast', shortLabel: 'Croston', fullLabel: "Croston's Method Forecast", minWidth: 108, kind: 'model', group: 'models' },
  { key: 'Best Fit Forecast', shortLabel: 'Best Fit', fullLabel: 'Best Fit Forecast', minWidth: 116, kind: 'best_fc', group: 'results' },
  { key: 'Manually Adjusted Forecast', shortLabel: 'Manual Adj.', fullLabel: 'Manually Adjusted Forecast', minWidth: 124, kind: 'manual_fc', group: 'results' },
  { key: 'Selected Forecast', shortLabel: 'Selected', fullLabel: 'Selected Forecast', minWidth: 122, kind: 'selected_fc', group: 'results' },
  { key: 'Selected Model', shortLabel: 'Selected Model', fullLabel: 'Selected Model', minWidth: 196, kind: 'sel_model', group: 'choice' },
  { key: 'Best Model', shortLabel: 'Best Model', fullLabel: 'Best Model', minWidth: 196, kind: 'best_model', group: 'choice' },
  { key: 'Eligibility Status', shortLabel: 'Eligibility', fullLabel: 'Eligibility Status', minWidth: 116, kind: 'eligibility', group: 'choice' },
];

const MODEL_NAME_TO_WORKBENCH_COL: Record<string, string> = {
  'Naive Forecast': 'Naive Forecast',
  'Seasonal Naive Forecast': 'Seasonal Naive Forecast',
  'Simple Moving Average': 'Moving Average Forecast',
  'Weighted Moving Average': 'Weighted Moving Average Forecast',
  'Simple Exponential Smoothing': 'Exponential Smoothing Forecast',
  "Holt's Linear Trend": 'Holt Forecast',
  'Holt-Winters Exponential Smoothing': 'Holt-Winters Forecast',
  'Linear Regression': 'Linear Regression Forecast',
  "Croston's Method": 'Croston Forecast',
};

const formatForecastNumber = (val: unknown): string | null => {
  if (val === null || val === undefined || val === '' || Number.isNaN(Number(val))) {
    return null;
  }
  return Number(val).toLocaleString(undefined, {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  });
};

export function ForecastWorkbenchCard({
  rows,
  isExporting,
  onExportExcel,
}: ForecastWorkbenchCardProps) {
  const [searchQuery, setSearchQuery] = useState('');

  const filteredRows = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return rows;
    return rows.filter((row) => {
      const prod = String(row['Product ID'] ?? '').toLowerCase();
      const loc = String(row['Location ID'] ?? '').toLowerCase();
      return prod.includes(q) || loc.includes(q);
    });
  }, [rows, searchQuery]);

  // Column 2 (Location ID) is frozen at the left edge of the scroll area,
  // offset by the width of column 1. Column 1 grows with long Product IDs, so its
  // real width is measured instead of assuming a fixed 120px; otherwise column
  // 2 slides over column 1 while scrolling horizontally.
  const scrollRef = useRef<HTMLDivElement>(null);
  const firstColHeaderRef = useRef<HTMLTableCellElement>(null);
  const hasRows = filteredRows.length > 0;

  useLayoutEffect(() => {
    const scrollEl = scrollRef.current;
    const firstColEl = firstColHeaderRef.current;
    if (!scrollEl || !firstColEl) return undefined;

    const syncOffset = () => {
      const width = firstColEl.getBoundingClientRect().width;
      scrollEl.style.setProperty('--fc-wb-sticky-2-left', `${width}px`);
    };
    syncOffset();

    const observer = new ResizeObserver(syncOffset);
    observer.observe(firstColEl);
    return () => observer.disconnect();
  }, [hasRows]);

  const eligibilityPillClass = (status: string): string => {
    const lower = status.toLowerCase();
    if (lower.includes('ineligible') || lower.includes('insufficient')) {
      return 'fc-wb-pill fc-wb-pill-ineligible';
    }
    if (lower.includes('review') || lower.includes('partial')) {
      return 'fc-wb-pill fc-wb-pill-review';
    }
    return 'fc-wb-pill fc-wb-pill-eligible';
  };

  return (
    <div className="fc-wb-card">
      <VStack gap={4}>
        {/* Header Bar */}
        <HStack hAlign="between" vAlign="end" wrap="wrap" gap={3}>
          <VStack gap={0.5}>
            <Heading level={3} weight="semibold">
              Forecast Workbench
            </Heading>
            <Text type="supporting" color="secondary">
              All series and algorithms ({filteredRows.length} of {rows.length} series)
            </Text>
          </VStack>

          <HStack gap={2} vAlign="end" wrap="wrap">
            <TextInput
              label="Filter by Product or Location"
              isLabelHidden
              placeholder="Filter Product or Location..."
              startIcon={<Search size={15} />}
              value={searchQuery}
              onChange={setSearchQuery}
              hasClear
              width={250}
            />
            <Button
              label="Export to Excel"
              variant="secondary"
              size="md"
              icon={<Download size={15} />}
              isLoading={isExporting}
              onClick={onExportExcel}
            />
          </HStack>
        </HStack>

        {filteredRows.length === 0 ? (
          <EmptyState
            isCompact
            title="No series match your filter"
            description="Clear or adjust the Product / Location filter to view workbench rows."
            actions={
              searchQuery ? (
                <Button label="Clear filter" variant="secondary" onClick={() => setSearchQuery('')} />
              ) : undefined
            }
          />
        ) : (
          <div className="fc-wb-scroll" ref={scrollRef}>
            <table className="fc-wb-table">
              <thead>
                <tr className="fc-wb-group-row">
                  <th colSpan={2} className="fc-wb-sticky-group fc-wb-group-series">
                    Series
                  </th>
                  <th colSpan={1} className="fc-wb-group-actuals">
                    Actuals
                  </th>
                  <th colSpan={9} className="fc-wb-group-models">
                    Statistical Models
                  </th>
                  <th colSpan={3} className="fc-wb-group-results">
                    Results
                  </th>
                  <th colSpan={3} className="fc-wb-group-choice">
                    Model Choice
                  </th>
                </tr>
                <tr className="fc-wb-col-row">
                  {WORKBENCH_COLUMNS.map((col) => {
                    const isSticky1 = col.kind === 'id1';
                    const isSticky2 = col.kind === 'id2';
                    const isNumeric =
                      col.kind === 'actual' ||
                      col.kind === 'model' ||
                      col.kind === 'best_fc' ||
                      col.kind === 'manual_fc' ||
                      col.kind === 'selected_fc';
                    const cls = [
                      isSticky1 ? 'fc-wb-sticky-1' : '',
                      isSticky2 ? 'fc-wb-sticky-2' : '',
                      isNumeric ? 'fc-wb-num' : '',
                    ]
                      .filter(Boolean)
                      .join(' ');

                    return (
                      <th
                        key={col.key}
                        ref={isSticky1 ? firstColHeaderRef : undefined}
                        className={cls}
                        style={{ minWidth: col.minWidth }}
                        title={col.fullLabel}
                      >
                        {col.shortLabel}
                      </th>
                    );
                  })}
                </tr>
              </thead>

              <tbody>
                {filteredRows.map((row, rowIdx) => {
                  const bestModel = String(row['Best Model'] ?? '');
                  const selectedModel = String(row['Selected Model'] ?? '');
                  const bestColKey = MODEL_NAME_TO_WORKBENCH_COL[bestModel] || '';
                  const modelsMatch =
                    Boolean(selectedModel) &&
                    Boolean(bestModel) &&
                    selectedModel === bestModel &&
                    !bestModel.toLowerCase().includes('no eligible');

                  return (
                    <tr key={String(row['Series Key'] ?? rowIdx)}>
                      {WORKBENCH_COLUMNS.map((col) => {
                        const rawVal = row[col.key];

                        if (col.kind === 'id1' || col.kind === 'id2') {
                          return (
                            <td
                              key={col.key}
                              className={col.kind === 'id1' ? 'fc-wb-sticky-1' : 'fc-wb-sticky-2'}
                              style={{ minWidth: col.minWidth, fontWeight: col.kind === 'id1' ? 600 : 500 }}
                            >
                              {String(rawVal ?? '—')}
                            </td>
                          );
                        }

                        if (col.kind === 'sel_model' || col.kind === 'best_model') {
                          const label = String(rawVal ?? 'N/A');
                          const isIneligible =
                            label === 'N/A' || label.toLowerCase().includes('no eligible');
                          let pillClass = 'fc-wb-pill fc-wb-pill-neutral';
                          if (!isIneligible) {
                            pillClass =
                              col.kind === 'sel_model' && !modelsMatch
                                ? 'fc-wb-pill fc-wb-pill-override'
                                : 'fc-wb-pill fc-wb-pill-match';
                          }
                          return (
                            <td key={col.key} style={{ minWidth: col.minWidth }}>
                              <span className={pillClass} title={label}>
                                {col.kind === 'sel_model' && modelsMatch ? (
                                  <Star size={12} fill="currentColor" />
                                ) : null}
                                {label}
                              </span>
                            </td>
                          );
                        }

                        if (col.kind === 'eligibility') {
                          const label = String(rawVal ?? 'Eligible');
                          return (
                            <td key={col.key} style={{ minWidth: col.minWidth }}>
                              <span className={eligibilityPillClass(label)}>{label}</span>
                            </td>
                          );
                        }

                        const formatted = formatForecastNumber(rawVal);

                        if (formatted === null) {
                          return (
                            <td
                              key={col.key}
                              className={`fc-wb-missing ${
                                col.kind === 'selected_fc' ? 'fc-wb-selected-col' : ''
                              }`}
                              style={{ minWidth: col.minWidth }}
                            >
                              —
                            </td>
                          );
                        }

                        if (col.kind === 'selected_fc') {
                          return (
                            <td
                              key={col.key}
                              className="fc-wb-num fc-wb-selected-col"
                              style={{ minWidth: col.minWidth }}
                            >
                              {formatted}
                            </td>
                          );
                        }

                        if (col.kind === 'manual_fc') {
                          return (
                            <td
                              key={col.key}
                              className="fc-wb-num fc-wb-manual-col"
                              style={{ minWidth: col.minWidth }}
                              title="Manually overridden forecast"
                            >
                              <span
                                style={{
                                  display: 'inline-flex',
                                  alignItems: 'center',
                                  gap: 5,
                                  justifyContent: 'flex-end',
                                }}
                              >
                                <Pencil size={12} />
                                {formatted}
                              </span>
                            </td>
                          );
                        }

                        const isWinningModelCell =
                          col.kind === 'model' && bestColKey === col.key;

                        return (
                          <td
                            key={col.key}
                            className="fc-wb-num"
                            style={{ minWidth: col.minWidth }}
                            title={isWinningModelCell ? `Best Fit Model: ${bestModel}` : undefined}
                          >
                            {isWinningModelCell ? (
                              <span className="fc-wb-best-cell">
                                <span className="fc-wb-teal-dot" />
                                {formatted}
                              </span>
                            ) : (
                              formatted
                            )}
                          </td>
                        );
                      })}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </VStack>
    </div>
  );
}
