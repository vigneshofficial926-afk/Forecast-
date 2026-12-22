import { useMemo, useState } from 'react';
import { Button } from '@astryxdesign/core/Button';
import { EmptyState } from '@astryxdesign/core/EmptyState';
import { Heading } from '@astryxdesign/core/Heading';
import { HStack } from '@astryxdesign/core/HStack';
import { Text } from '@astryxdesign/core/Text';
import { VStack } from '@astryxdesign/core/VStack';
import { Download } from 'lucide-react';

interface PeriodBreakdownCardProps {
  seriesKey: string;
  activeModel: string;
  rows: Array<Record<string, any>>;
}

type PeriodFilter = 'all' | 'historical' | 'forecast';

const fmtNum = (val: unknown): string | null => {
  if (val === null || val === undefined || val === '' || Number.isNaN(Number(val))) {
    return null;
  }
  return Number(val).toLocaleString(undefined, {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  });
};

const isHistoricalType = (recordType: unknown): boolean => {
  const s = String(recordType ?? '').toLowerCase();
  return s === 'historical' || s === 'actual';
};

export function PeriodBreakdownCard({
  seriesKey,
  activeModel,
  rows,
}: PeriodBreakdownCardProps) {
  const [filter, setFilter] = useState<PeriodFilter>('all');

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

  const handleExportCsv = () => {
    if (filteredRows.length === 0) return;
    const headers = ['Period', 'Type', 'Actual', 'Forecast', 'Lower Bound', 'Upper Bound'];
    const lines = [
      headers.join(','),
      ...filteredRows.map((r) =>
        [
          String(r.Period ?? ''),
          String(r['Record Type'] ?? ''),
          r.Actual ?? '',
          r.Forecast ?? '',
          r['Lower Bound'] ?? '',
          r['Upper Bound'] ?? '',
        ]
          .map((v) => `"${String(v).replace(/"/g, '""')}"`)
          .join(','),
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

  return (
    <div className="fc-wb-card">
      <VStack gap={4}>
        <HStack hAlign="between" vAlign="end" wrap="wrap" gap={3}>
          <VStack gap={0.5}>
            <Heading level={3} weight="semibold">
              Demand Forecast Grid · {seriesKey}
            </Heading>
            <Text type="supporting" color="secondary">
              {stats.histCount} historical &amp; {stats.fcCount} forecast periods · Active model:{' '}
              <strong>{activeModel || 'N/A'}</strong>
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
              size="md"
              icon={<Download size={15} />}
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
          <div className="fc-period-scroll">
            <table className="fc-period-table">
              <thead>
                <tr>
                  <th style={{ width: '16%' }}>Period</th>
                  <th style={{ width: '14%' }}>Type</th>
                  <th className="fc-wb-num" style={{ width: '17%' }}>
                    Actual
                  </th>
                  <th className="fc-wb-num" style={{ width: '19%' }}>
                    Forecast
                  </th>
                  <th className="fc-wb-num" style={{ width: '17%' }}>
                    Lower Bound
                  </th>
                  <th className="fc-wb-num" style={{ width: '17%' }}>
                    Upper Bound
                  </th>
                </tr>
              </thead>
              <tbody>
                {filteredRows.map((row, idx) => {
                  const isHist = isHistoricalType(row['Record Type']);
                  const actualStr = fmtNum(row.Actual);
                  const fcStr = fmtNum(row.Forecast);
                  const lbStr = fmtNum(row['Lower Bound']);
                  const ubStr = fmtNum(row['Upper Bound']);

                  return (
                    <tr
                      key={String(row.__id ?? `${row.Period}-${idx}`)}
                      className={isHist ? undefined : 'fc-period-row-forecast'}
                    >
                      <td className="fc-period-date">{String(row.Period ?? '—')}</td>
                      <td>
                        <span
                          className={
                            isHist
                              ? 'fc-wb-pill fc-wb-pill-neutral'
                              : 'fc-wb-pill fc-wb-pill-match'
                          }
                        >
                          {String(row['Record Type'] ?? (isHist ? 'Historical' : 'Forecast'))}
                        </span>
                      </td>
                      <td className={actualStr === null ? 'fc-wb-num fc-period-dash' : 'fc-wb-num'}>
                        {actualStr ?? '—'}
                      </td>
                      <td
                        className={
                          fcStr === null
                            ? 'fc-wb-num fc-period-dash'
                            : 'fc-wb-num fc-period-forecast-val'
                        }
                      >
                        {fcStr ?? '—'}
                      </td>
                      <td className={lbStr === null ? 'fc-wb-num fc-period-dash' : 'fc-wb-num'}>
                        {lbStr ?? '—'}
                      </td>
                      <td className={ubStr === null ? 'fc-wb-num fc-period-dash' : 'fc-wb-num'}>
                        {ubStr ?? '—'}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
              <tfoot>
                <tr>
                  <td colSpan={2}>Summary Totals</td>
                  <td className="fc-wb-num">
                    {stats.totalActual.toLocaleString(undefined, {
                      minimumFractionDigits: 1,
                      maximumFractionDigits: 1,
                    })}
                  </td>
                  <td className="fc-wb-num fc-period-forecast-val">
                    {stats.totalForecast.toLocaleString(undefined, {
                      minimumFractionDigits: 1,
                      maximumFractionDigits: 1,
                    })}
                  </td>
                  <td colSpan={2} className="fc-period-summary-note">
                    {filteredRows.length} rows displayed
                  </td>
                </tr>
              </tfoot>
            </table>
          </div>
        )}
      </VStack>
    </div>
  );
}
