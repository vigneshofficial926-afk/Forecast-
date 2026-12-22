import { Fragment, useEffect, useMemo, useRef, useState } from 'react';
import { Button } from '@astryxdesign/core/Button';
import { EmptyState } from '@astryxdesign/core/EmptyState';
import { Heading } from '@astryxdesign/core/Heading';
import { HStack } from '@astryxdesign/core/HStack';
import { Text } from '@astryxdesign/core/Text';
import { VStack } from '@astryxdesign/core/VStack';
import { Download } from 'lucide-react';
import { formatQuantity } from '../utils/numberFormat';

interface PeriodBreakdownCardProps {
  seriesKey: string;
  activeModel: string;
  frequency?: string;
  rows: Array<Record<string, any>>;
}

type PeriodFilter = 'all' | 'historical' | 'forecast';

const SHORT_MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

const isHistoricalType = (recordType: unknown): boolean => {
  const s = String(recordType ?? '').toLowerCase();
  return s === 'historical' || s === 'actual';
};

function formatDisplayPeriod(period: unknown, frequency: string): string {
  const raw = String(period ?? '').trim();
  if (!raw) return '—';
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(raw);
  if (!m) return raw;
  const year = m[1];
  const monthIdx = Math.max(0, Math.min(11, Number(m[2]) - 1));
  const day = Number(m[3]);
  const monthName = SHORT_MONTHS[monthIdx];
  if (frequency.toLowerCase() === 'monthly') {
    return `${monthName} ${year}`;
  }
  return `${day} ${monthName} ${year}`;
}

function getFrequencyUnitWord(count: number, frequency: string): string {
  const lower = frequency.toLowerCase();
  if (lower === 'monthly') return count === 1 ? 'month' : 'months';
  if (lower === 'daily') return count === 1 ? 'day' : 'days';
  return count === 1 ? 'week' : 'weeks';
}

function formatRawCsvNumeric(val: unknown): string {
  if (val === null || val === undefined || val === '') return '';
  const num = typeof val === 'number' ? val : Number(val);
  return Number.isFinite(num) ? String(num) : '';
}

export function PeriodBreakdownCard({
  seriesKey,
  activeModel,
  frequency = 'Monthly',
  rows,
}: PeriodBreakdownCardProps) {
  const [filter, setFilter] = useState<PeriodFilter>('all');
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const anchorRowRef = useRef<HTMLTableRowElement | null>(null);

  const sourceIsWholeUnits = useMemo(() => {
    const actualNums: number[] = [];
    for (const r of rows) {
      if (isHistoricalType(r['Record Type']) && r.Actual != null && r.Actual !== '') {
        const n = Number(r.Actual);
        if (Number.isFinite(n)) actualNums.push(n);
      }
    }
    if (actualNums.length === 0) return false;
    return actualNums.every((n) => Math.abs(n - Math.round(n)) < 1e-6);
  }, [rows]);

  const displayDecimals = sourceIsWholeUnits ? 0 : 1;

  const fmtCell = (val: unknown): string | null => {
    const formatted = formatQuantity(val, displayDecimals);
    return formatted === '—' ? null : formatted;
  };

  const stats = useMemo(() => {
    let histCount = 0;
    let fcCount = 0;
    let totalActual = 0;
    let totalForecast = 0;
    for (const r of rows) {
      if (isHistoricalType(r['Record Type'])) {
        histCount += 1;
        if (r.Actual != null && !Number.isNaN(Number(r.Actual))) {
          totalActual += Number(r.Actual);
        }
      } else {
        fcCount += 1;
        if (r.Forecast != null && !Number.isNaN(Number(r.Forecast))) {
          totalForecast += Number(r.Forecast);
        }
      }
    }
    return { histCount, fcCount, totalActual, totalForecast };
  }, [rows]);

  const filteredRows = useMemo(() => {
    if (filter === 'historical') {
      return rows.filter((r) => isHistoricalType(r['Record Type']));
    }
    if (filter === 'forecast') {
      return rows.filter((r) => !isHistoricalType(r['Record Type']));
    }
    return rows;
  }, [rows, filter]);

  const firstForecastIdx = useMemo(
    () => filteredRows.findIndex((r) => !isHistoricalType(r['Record Type'])),
    [filteredRows],
  );
  const anchorActualIdx = firstForecastIdx > 0 ? Math.max(0, firstForecastIdx - 4) : -1;

  useEffect(() => {
    const container = scrollRef.current;
    if (!container) return;
    if (filter === 'all' && anchorRowRef.current) {
      const raf = window.requestAnimationFrame(() => {
        if (!scrollRef.current || !anchorRowRef.current) return;
        const headerEl = scrollRef.current.querySelector('thead');
        const headerHeight = headerEl ? headerEl.getBoundingClientRect().height : 42;
        scrollRef.current.scrollTop = Math.max(0, anchorRowRef.current.offsetTop - headerHeight);
      });
      return () => window.cancelAnimationFrame(raf);
    }
    container.scrollTop = 0;
  }, [filter, seriesKey, rows.length]);

  const handleExportCsv = () => {
    if (filteredRows.length === 0) return;
    const escapeCsvText = (v: unknown) => `"${String(v ?? '').replace(/"/g, '""')}"`;
    const headers = ['Period', 'Type', 'Actual', 'Forecast', 'Lower Bound', 'Upper Bound'];
    const lines = [
      headers.join(','),
      ...filteredRows.map((r) =>
        [
          escapeCsvText(r.Period),
          escapeCsvText(r['Record Type']),
          formatRawCsvNumeric(r.Actual),
          formatRawCsvNumeric(r.Forecast),
          formatRawCsvNumeric(r['Lower Bound']),
          formatRawCsvNumeric(r['Upper Bound']),
        ].join(','),
      ),
    ];
    const blob = new Blob([lines.join('\n')], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `demand_forecast_grid_${seriesKey.replace(/[^a-zA-Z0-9_-]+/g, '_')}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const showTypeCol = filter === 'all';
  const showActualCol = filter !== 'forecast';
  const showForecastCol = filter !== 'historical';
  const showRangeCol = filter !== 'historical';
  const colCount =
    1 + (showTypeCol ? 1 : 0) + (showActualCol ? 1 : 0) + (showForecastCol ? 1 : 0) + (showRangeCol ? 1 : 0);

  const histLabel = `Actuals, ${stats.histCount} ${getFrequencyUnitWord(stats.histCount, frequency)}`;
  const fcLabel = `Forecast, ${stats.fcCount} ${getFrequencyUnitWord(stats.fcCount, frequency)}`;

  return (
    <VStack gap={3}>
      <HStack hAlign="between" vAlign="end" wrap="wrap" gap={3}>
        <VStack gap={0.5}>
          <Heading level={3} weight="semibold">
            Demand forecast grid · {seriesKey}
          </Heading>
          <Text type="supporting" size="sm" color="secondary">
            {stats.histCount} historical, {stats.fcCount} forecast · {activeModel || 'N/A'}
          </Text>
        </VStack>

        <HStack gap={2} vAlign="center" wrap="wrap">
          <div className="fc-period-filter-group" role="tablist" aria-label="Filter period type">
            {(
              [
                { id: 'all', label: `All (${rows.length})` },
                { id: 'historical', label: `Historical (${stats.histCount})` },
                { id: 'forecast', label: `Forecast (${stats.fcCount})` },
              ] as const
            ).map((opt) => (
              <button
                key={opt.id}
                type="button"
                role="tab"
                aria-selected={filter === opt.id}
                className={`fc-period-filter-btn ${filter === opt.id ? 'is-active' : ''}`}
                onClick={() => setFilter(opt.id)}
              >
                {opt.label}
              </button>
            ))}
          </div>

          <Button
            label="Export CSV"
            variant="secondary"
            size="sm"
            icon={<Download size={14} />}
            isDisabled={filteredRows.length === 0}
            onClick={handleExportCsv}
          />
        </HStack>
      </HStack>

      {filteredRows.length === 0 ? (
        <EmptyState
          isCompact
          title="No periods in this view"
          description="Switch to All to view both historical and forecast rows."
        />
      ) : (
        <div ref={scrollRef} className="fc-period-scroll">
          <table
            className={`fc-period-table ${
              filter === 'all' ? 'fc-period-table-all' : 'fc-period-table-compact'
            }`}
          >
            <thead>
              <tr>
                <th style={{ width: filter === 'all' ? '18%' : filter === 'historical' ? '50%' : '32%' }}>
                  Period
                </th>
                {showTypeCol ? <th style={{ width: '14%' }}>Type</th> : null}
                {showActualCol ? (
                  <th
                    className="fc-wb-num"
                    style={{ width: filter === 'all' ? '22%' : '50%' }}
                  >
                    Actual
                  </th>
                ) : null}
                {showForecastCol ? (
                  <th
                    className="fc-wb-num"
                    style={{ width: filter === 'all' ? '24%' : '32%' }}
                  >
                    Forecast
                  </th>
                ) : null}
                {showRangeCol ? (
                  <th
                    className="fc-wb-num"
                    style={{ width: filter === 'all' ? '22%' : '36%' }}
                  >
                    Expected range
                  </th>
                ) : null}
              </tr>
            </thead>
            <tbody>
              {filteredRows.map((row, idx) => {
                const isHist = isHistoricalType(row['Record Type']);
                const actualStr = fmtCell(row.Actual);
                const fcStr = fmtCell(row.Forecast);
                const lbStr = fmtCell(row['Lower Bound']);
                const ubStr = fmtCell(row['Upper Bound']);
                const rangeStr = lbStr !== null && ubStr !== null ? `${lbStr} – ${ubStr}` : null;
                const showForecastDivider = filter === 'all' && idx === firstForecastIdx && firstForecastIdx > 0;
                const periodDisplay = formatDisplayPeriod(row.Period, frequency);

                return (
                  <Fragment key={String(row.__id ?? `${row.Period}-${idx}`)}>
                    {showForecastDivider ? (
                      <tr className="fc-period-divider-row">
                        <td colSpan={colCount}>
                          <div className="fc-period-divider-inner">
                            <span className="fc-period-divider-line" />
                            <span className="fc-period-divider-tag">
                              Forecast starts · {periodDisplay}
                            </span>
                            <span className="fc-period-divider-line" />
                          </div>
                        </td>
                      </tr>
                    ) : null}
                    <tr
                      ref={filter === 'all' && idx === anchorActualIdx ? anchorRowRef : undefined}
                    >
                      <td className="fc-period-date" title={String(row.Period ?? '')}>
                        {periodDisplay}
                      </td>
                      {showTypeCol ? (
                        <td>
                          <span className={isHist ? 'fc-period-type-hist' : 'fc-period-type-fc'}>
                            {String(row['Record Type'] ?? (isHist ? 'Historical' : 'Forecast'))}
                          </span>
                        </td>
                      ) : null}
                      {showActualCol ? (
                        <td className={actualStr === null ? 'fc-wb-num fc-period-dash' : 'fc-wb-num'}>
                          {actualStr ?? '—'}
                        </td>
                      ) : null}
                      {showForecastCol ? (
                        <td
                          className={
                            fcStr === null
                              ? 'fc-wb-num fc-period-dash'
                              : 'fc-wb-num fc-period-forecast-val'
                          }
                        >
                          {fcStr ?? '—'}
                        </td>
                      ) : null}
                      {showRangeCol ? (
                        <td className={rangeStr === null ? 'fc-wb-num fc-period-dash' : 'fc-wb-num'}>
                          {rangeStr ?? '—'}
                        </td>
                      ) : null}
                    </tr>
                  </Fragment>
                );
              })}
            </tbody>
            <tfoot>
              {filter === 'all' ? (
                <tr>
                  <td colSpan={2}>Totals</td>
                  <td className="fc-wb-num">
                    <div className="fc-period-total-stack">
                      <span className="fc-period-total-label">{histLabel}</span>
                      <span>{formatQuantity(stats.totalActual, displayDecimals)}</span>
                    </div>
                  </td>
                  <td className="fc-wb-num fc-period-forecast-val">
                    <div className="fc-period-total-stack">
                      <span className="fc-period-total-label">{fcLabel}</span>
                      <span>{formatQuantity(stats.totalForecast, displayDecimals)}</span>
                    </div>
                  </td>
                  <td />
                </tr>
              ) : filter === 'historical' ? (
                <tr>
                  <td>{histLabel}</td>
                  <td className="fc-wb-num">
                    {formatQuantity(stats.totalActual, displayDecimals)}
                  </td>
                </tr>
              ) : (
                <tr>
                  <td>{fcLabel}</td>
                  <td className="fc-wb-num fc-period-forecast-val">
                    {formatQuantity(stats.totalForecast, displayDecimals)}
                  </td>
                  <td />
                </tr>
              )}
            </tfoot>
          </table>
        </div>
      )}
    </VStack>
  );
}
