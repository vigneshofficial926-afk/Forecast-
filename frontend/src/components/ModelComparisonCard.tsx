import { useEffect, useMemo, useState } from 'react';
import { Button } from '@astryxdesign/core/Button';
import { EmptyState } from '@astryxdesign/core/EmptyState';
import { Heading } from '@astryxdesign/core/Heading';
import { HStack } from '@astryxdesign/core/HStack';
import { Selector } from '@astryxdesign/core/Selector';
import { Text } from '@astryxdesign/core/Text';
import { Tooltip } from '@astryxdesign/core/Tooltip';
import { VStack } from '@astryxdesign/core/VStack';
import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  ChevronDown,
  ChevronRight,
  Info,
  RotateCcw,
} from 'lucide-react';
import { formatPercent, formatQuantity } from '../utils/numberFormat';

interface ModelComparisonCardProps {
  comparison: Array<Record<string, any>>;
  selectedSeries: string;
  primaryMetric: string;
  seriesSelectedModels: Record<string, string>;
  seriesBestModels: Record<string, string>;
}

type SortField =
  | 'Product ID'
  | 'Location ID'
  | 'Model Name'
  | 'WAPE'
  | 'MAE'
  | 'RMSE'
  | 'MAPE'
  | 'Forecast Bias'
  | 'Rank';

type SortDirection = 'asc' | 'desc';

type RowStatusKind = 'best' | 'eligible' | 'nottested';

const ALL_FILTER = '__ALL__';

const METRIC_TOOLTIPS: Record<string, string> = {
  WAPE: 'Weighted Absolute Percentage Error: sum of absolute errors divided by total actual volume across validation folds. Lower is better; safe when actuals contain zeros.',
  MAE: 'Mean Absolute Error: average absolute difference between backtest forecasts and actuals in demand units. Lower is better.',
  RMSE: 'Root Mean Squared Error: square root of average squared error in demand units; penalizes larger misses more than MAE. Lower is better.',
  MAPE: 'Mean Absolute Percentage Error: average percentage error per validation period (omitted when actuals include zeros). Lower is better.',
  'Forecast Bias':
    'Forecast Bias: signed percentage tendency to over-forecast (positive) or under-forecast (negative). Closer to 0% is better.',
  Rank: 'Backtesting rank ordered by the selected primary accuracy metric among eligible models (1 = best fit).',
};

interface NormalizedComparisonRow {
  id: string;
  seriesKey: string;
  productId: string;
  locationId: string;
  modelName: string;
  wape: number | null;
  mae: number | null;
  rmse: number | null;
  mape: number | null;
  bias: number | null;
  rank: number | null;
  statusKind: RowStatusKind;
  statusLabel: 'Best fit' | 'Eligible' | 'Not tested';
  isActiveSelected: boolean;
  notes: string;
}

function toFiniteNumber(val: unknown): number | null {
  if (val === null || val === undefined || val === '') return null;
  const num = typeof val === 'number' ? val : Number(val);
  return Number.isFinite(num) ? num : null;
}

function splitSeriesKeyFallback(seriesKey: string): { product: string; location: string } {
  const parts = seriesKey.split(' | ');
  if (parts.length >= 2) {
    return {
      product: parts[0],
      location: parts.slice(1).join(' | '),
    };
  }
  return { product: seriesKey, location: '' };
}

function deriveNotes(row: Record<string, any>, statusKind: RowStatusKind): string {
  const detail = String(row['Status Detail'] ?? row['Status Reason'] ?? '').trim();
  if (detail) return detail;
  if (statusKind === 'nottested') {
    const sel = String(row['Selection Status'] ?? '').trim();
    const mod = String(row['Model Status'] ?? '').trim();
    const raw = sel || mod;
    if (raw) {
      return raw.replace(/^Ineligible\s*[—-]\s*/i, '').replace(/^(Skipped|Failed)\s*-\s*/i, '');
    }
    return 'Skipped during backtesting evaluation.';
  }
  return '—';
}

export function ModelComparisonCard({
  comparison,
  selectedSeries,
  primaryMetric,
  seriesSelectedModels,
  seriesBestModels,
}: ModelComparisonCardProps) {
  const { products, locations, seriesProdLocMap } = useMemo(() => {
    const prodSet = new Set<string>();
    const locSet = new Set<string>();
    const map = new Map<string, { product: string; location: string }>();

    for (const r of comparison) {
      const p = String(r['Product ID'] ?? '').trim();
      const l = String(r['Location ID'] ?? '').trim();
      const sk = String(r['Series Key'] ?? `${p} | ${l}`);
      if (p) prodSet.add(p);
      if (l) locSet.add(l);
      if (sk && !map.has(sk)) {
        map.set(sk, { product: p, location: l });
      }
    }

    return {
      products: Array.from(prodSet),
      locations: Array.from(locSet),
      seriesProdLocMap: map,
    };
  }, [comparison]);

  const defaultSelection = useMemo(() => {
    if (!selectedSeries) {
      return { product: ALL_FILTER, location: ALL_FILTER };
    }
    const mapped = seriesProdLocMap.get(selectedSeries);
    if (mapped) return mapped;
    return splitSeriesKeyFallback(selectedSeries);
  }, [selectedSeries, seriesProdLocMap]);

  const [productFilter, setProductFilter] = useState<string>(defaultSelection.product);
  const [locationFilter, setLocationFilter] = useState<string>(defaultSelection.location);
  const [sortField, setSortField] = useState<SortField>('Rank');
  const [sortDir, setSortDir] = useState<SortDirection>('asc');
  const [showUntested, setShowUntested] = useState<boolean>(false);

  // Sync filters to the series selected above when user switches series
  useEffect(() => {
    setProductFilter(defaultSelection.product || ALL_FILTER);
    setLocationFilter(defaultSelection.location || ALL_FILTER);
    setShowUntested(false);
  }, [defaultSelection.product, defaultSelection.location]);

  const normalizedRows = useMemo<NormalizedComparisonRow[]>(() => {
    return comparison.map((r, idx) => {
      const productId = String(r['Product ID'] ?? '');
      const locationId = String(r['Location ID'] ?? '');
      const seriesKey = String(r['Series Key'] ?? `${productId} | ${locationId}`);
      const modelName = String(r['Model Name'] ?? '');
      const modelStatus = String(r['Model Status'] ?? '');
      const selStatus = String(r['Selection Status'] ?? '');

      const isTested = modelStatus === 'Valid' && !selStatus.startsWith('Ineligible');
      const isBest =
        isTested &&
        (Boolean(r['Is Best']) ||
          selStatus.includes('Best Fit') ||
          seriesBestModels[seriesKey] === modelName);
      const isActiveSelected =
        isTested &&
        (Boolean(r['Is Selected']) || seriesSelectedModels[seriesKey] === modelName);

      const statusKind: RowStatusKind = !isTested
        ? 'nottested'
        : isBest
          ? 'best'
          : 'eligible';
      const statusLabel =
        statusKind === 'best' ? 'Best fit' : statusKind === 'eligible' ? 'Eligible' : 'Not tested';

      return {
        id: `${seriesKey}::${modelName}::${idx}`,
        seriesKey,
        productId,
        locationId,
        modelName,
        wape: toFiniteNumber(r.WAPE),
        mae: toFiniteNumber(r.MAE),
        rmse: toFiniteNumber(r.RMSE),
        mape: toFiniteNumber(r.MAPE),
        bias: toFiniteNumber(r['Forecast Bias']),
        rank: toFiniteNumber(r['Model Rank'] ?? r.Rank),
        statusKind,
        statusLabel,
        isActiveSelected,
        notes: deriveNotes(r, statusKind),
      };
    });
  }, [comparison, seriesBestModels, seriesSelectedModels]);

  const filteredRows = useMemo(() => {
    return normalizedRows.filter((row) => {
      if (productFilter !== ALL_FILTER && row.productId !== productFilter) return false;
      if (locationFilter !== ALL_FILTER && row.locationId !== locationFilter) return false;
      return true;
    });
  }, [normalizedRows, productFilter, locationFilter]);

  const uniqueFilteredSeries = useMemo(() => {
    const s = new Set<string>();
    for (const r of filteredRows) s.add(r.seriesKey);
    return Array.from(s);
  }, [filteredRows]);

  const isSingleSeriesSelected =
    (productFilter !== ALL_FILTER && locationFilter !== ALL_FILTER) ||
    (filteredRows.length > 0 && uniqueFilteredSeries.length === 1);

  const showSeriesCols = !isSingleSeriesSelected;

  const { testedRows, untestedRows } = useMemo(() => {
    const tested: NormalizedComparisonRow[] = [];
    const untested: NormalizedComparisonRow[] = [];
    for (const row of filteredRows) {
      if (row.statusKind === 'nottested') {
        untested.push(row);
      } else {
        tested.push(row);
      }
    }

    const dirMult = sortDir === 'asc' ? 1 : -1;

    const getNumericValue = (row: NormalizedComparisonRow, field: SortField): number | null => {
      switch (field) {
        case 'WAPE':
          return row.wape;
        case 'MAE':
          return row.mae;
        case 'RMSE':
          return row.rmse;
        case 'MAPE':
          return row.mape;
        case 'Forecast Bias':
          return row.bias;
        case 'Rank':
          return row.rank;
        default:
          return null;
      }
    };

    tested.sort((a, b) => {
      if (sortField === 'Product ID' || sortField === 'Location ID' || sortField === 'Model Name') {
        const av =
          sortField === 'Product ID'
            ? a.productId
            : sortField === 'Location ID'
              ? a.locationId
              : a.modelName;
        const bv =
          sortField === 'Product ID'
            ? b.productId
            : sortField === 'Location ID'
              ? b.locationId
              : b.modelName;
        const cmp = av.localeCompare(bv) * dirMult;
        if (cmp !== 0) return cmp;
      } else {
        const av = getNumericValue(a, sortField);
        const bv = getNumericValue(b, sortField);
        if (av === null && bv !== null) return 1;
        if (av !== null && bv === null) return -1;
        if (av !== null && bv !== null && av !== bv) {
          return (av - bv) * dirMult;
        }
      }

      // Deterministic tie-breakers: series key, then Rank asc, then model name
      if (a.seriesKey !== b.seriesKey) {
        return a.seriesKey.localeCompare(b.seriesKey);
      }
      const ra = a.rank ?? Number.POSITIVE_INFINITY;
      const rb = b.rank ?? Number.POSITIVE_INFINITY;
      if (ra !== rb) return ra - rb;
      return a.modelName.localeCompare(b.modelName);
    });

    untested.sort((a, b) => {
      if (a.seriesKey !== b.seriesKey) return a.seriesKey.localeCompare(b.seriesKey);
      return a.modelName.localeCompare(b.modelName);
    });

    return { testedRows: tested, untestedRows: untested };
  }, [filteredRows, sortField, sortDir]);

  const handleSort = (field: SortField) => {
    if (sortField === field) {
      setSortDir((prev) => (prev === 'asc' ? 'desc' : 'asc'));
    } else {
      setSortField(field);
      setSortDir('asc');
    }
  };

  const renderSortIcon = (field: SortField) => {
    if (sortField !== field) {
      return <ArrowUpDown size={13} className="fc-cmp-sort-icon" aria-hidden="true" />;
    }
    return sortDir === 'asc' ? (
      <ArrowUp size={13} className="fc-cmp-sort-icon is-active" aria-hidden="true" />
    ) : (
      <ArrowDown size={13} className="fc-cmp-sort-icon is-active" aria-hidden="true" />
    );
  };

  const renderHeaderCell = (
    field: SortField,
    label: string,
    options?: { align?: 'left' | 'right'; tooltipKey?: string },
  ) => {
    const isNumeric = options?.align === 'right';
    const isSorted = sortField === field;
    const tooltipText = options?.tooltipKey ? METRIC_TOOLTIPS[options.tooltipKey] : undefined;

    const buttonEl = (
      <button
        type="button"
        className={`fc-cmp-sort-btn ${isNumeric ? 'is-right' : ''}`}
        onClick={() => handleSort(field)}
        aria-label={tooltipText ? `${label}. ${tooltipText}` : `Sort by ${label}`}
      >
        <span>{label}</span>
        {tooltipText ? <Info size={12} className="fc-cmp-info-icon" aria-hidden="true" /> : null}
        {renderSortIcon(field)}
      </button>
    );

    return (
      <th
        className={isNumeric ? 'fc-wb-num' : undefined}
        aria-sort={isSorted ? (sortDir === 'asc' ? 'ascending' : 'descending') : 'none'}
      >
        {tooltipText ? (
          <Tooltip content={tooltipText} placement="above" hasHoverIndication={false}>
            {buttonEl}
          </Tooltip>
        ) : (
          buttonEl
        )}
      </th>
    );
  };

  const isShowingAll = productFilter === ALL_FILTER && locationFilter === ALL_FILTER;
  const activeSeriesLabel =
    isSingleSeriesSelected && uniqueFilteredSeries.length === 1
      ? uniqueFilteredSeries[0]
      : productFilter !== ALL_FILTER && locationFilter !== ALL_FILTER
        ? `${productFilter} | ${locationFilter}`
        : null;

  const colCount = (showSeriesCols ? 2 : 0) + 9;
  const untestedLabel =
    untestedRows.length === 1 ? '1 model not tested' : `${untestedRows.length} models not tested`;

  const renderRow = (row: NormalizedComparisonRow, isUntested: boolean) => {
    const rowClass =
      row.statusKind === 'best'
        ? 'fc-cmp-row-best'
        : isUntested
          ? 'fc-cmp-row-untested'
          : undefined;
    const statusPillClass =
      row.statusKind === 'best'
        ? 'fc-cmp-pill fc-cmp-pill-best'
        : row.statusKind === 'eligible'
          ? 'fc-cmp-pill fc-cmp-pill-eligible'
          : 'fc-cmp-pill fc-cmp-pill-nottested';

    return (
      <tr key={row.id} className={rowClass}>
        {showSeriesCols ? <td className="fc-cmp-nowrap">{row.productId || '—'}</td> : null}
        {showSeriesCols ? <td className="fc-cmp-nowrap">{row.locationId || '—'}</td> : null}
        <td className="fc-cmp-model-cell">
          <span className="fc-cmp-model-wrap">
            <span>{row.modelName}</span>
            {row.isActiveSelected && row.statusKind !== 'best' ? (
              <span className="fc-cmp-active-tag">Selected</span>
            ) : null}
          </span>
        </td>
        <td className={row.wape === null ? 'fc-wb-num fc-period-dash' : 'fc-wb-num'}>
          {row.wape !== null ? formatPercent(row.wape, false, 1) : '—'}
        </td>
        <td className={row.mae === null ? 'fc-wb-num fc-period-dash' : 'fc-wb-num'}>
          {row.mae !== null ? formatQuantity(row.mae, 1) : '—'}
        </td>
        <td className={row.rmse === null ? 'fc-wb-num fc-period-dash' : 'fc-wb-num'}>
          {row.rmse !== null ? formatQuantity(row.rmse, 1) : '—'}
        </td>
        <td className={row.mape === null ? 'fc-wb-num fc-period-dash' : 'fc-wb-num'}>
          {row.mape !== null ? formatPercent(row.mape, false, 1) : '—'}
        </td>
        <td className={row.bias === null ? 'fc-wb-num fc-period-dash' : 'fc-wb-num'}>
          {row.bias !== null ? formatPercent(row.bias, false, 1) : '—'}
        </td>
        <td className={row.rank === null ? 'fc-wb-num fc-period-dash' : 'fc-wb-num fc-cmp-rank-cell'}>
          {row.rank !== null ? `#${Math.round(row.rank)}` : '—'}
        </td>
        <td className="fc-cmp-nowrap">
          <span className={statusPillClass}>{row.statusLabel}</span>
        </td>
        <td className="fc-cmp-notes-cell">{row.notes}</td>
      </tr>
    );
  };

  return (
    <VStack gap={3}>
      {/* Header & Filter Bar */}
      <HStack hAlign="between" vAlign="end" wrap="wrap" gap={3}>
        <VStack gap={0.5}>
          <Heading level={3} weight="semibold">
            Model comparison{activeSeriesLabel ? ` · ${activeSeriesLabel}` : ''}
          </Heading>
          <Text type="supporting" size="sm" color="secondary">
            {activeSeriesLabel
              ? `Ranked by ${primaryMetric} · ${testedRows.length} tested${
                  untestedRows.length > 0 ? `, ${untestedRows.length} not tested` : ''
                }`
              : `${uniqueFilteredSeries.length} series · ${testedRows.length} tested${
                  untestedRows.length > 0 ? `, ${untestedRows.length} not tested` : ''
                }`}
          </Text>
        </VStack>

        <div className="fc-cmp-filter-bar">
          <Selector
            label="Product"
            value={productFilter}
            onChange={setProductFilter}
            options={[
              { value: ALL_FILTER, label: 'All products' },
              ...products.map((p) => ({ value: p, label: p })),
            ]}
            hasSearch={products.length > 8}
            width="100%"
          />
          <Selector
            label="Location"
            value={locationFilter}
            onChange={setLocationFilter}
            options={[
              { value: ALL_FILTER, label: 'All locations' },
              ...locations.map((l) => ({ value: l, label: l })),
            ]}
            hasSearch={locations.length > 8}
            width="100%"
          />
          <div className="fc-cmp-filter-action">
            {!isShowingAll ? (
              <Button
                label="Show all"
                variant="secondary"
                size="sm"
                onClick={() => {
                  setProductFilter(ALL_FILTER);
                  setLocationFilter(ALL_FILTER);
                }}
              />
            ) : selectedSeries ? (
              <Button
                label="Selected series"
                variant="secondary"
                size="sm"
                icon={<RotateCcw size={13} />}
                onClick={() => {
                  setProductFilter(defaultSelection.product || ALL_FILTER);
                  setLocationFilter(defaultSelection.location || ALL_FILTER);
                }}
              />
            ) : null}
          </div>
        </div>
      </HStack>

      {filteredRows.length === 0 ? (
        <EmptyState
          isCompact
          title="No model evaluations match this filter"
          description="No backtesting records exist for the chosen Product and Location combination."
          actions={
            <Button
              label="Show all"
              variant="secondary"
              onClick={() => {
                setProductFilter(ALL_FILTER);
                setLocationFilter(ALL_FILTER);
              }}
            />
          }
        />
      ) : (
        <div className="fc-cmp-scroll">
          <table
            className={`fc-cmp-table ${showSeriesCols ? 'fc-cmp-table-multi' : 'fc-cmp-table-single'}`}
          >
            <thead>
              <tr>
                {showSeriesCols ? renderHeaderCell('Product ID', 'Product') : null}
                {showSeriesCols ? renderHeaderCell('Location ID', 'Location') : null}
                {renderHeaderCell('Model Name', 'Model')}
                {renderHeaderCell('WAPE', 'WAPE %', { align: 'right', tooltipKey: 'WAPE' })}
                {renderHeaderCell('MAE', 'MAE', { align: 'right', tooltipKey: 'MAE' })}
                {renderHeaderCell('RMSE', 'RMSE', { align: 'right', tooltipKey: 'RMSE' })}
                {renderHeaderCell('MAPE', 'MAPE %', { align: 'right', tooltipKey: 'MAPE' })}
                {renderHeaderCell('Forecast Bias', 'Bias %', {
                  align: 'right',
                  tooltipKey: 'Forecast Bias',
                })}
                {renderHeaderCell('Rank', 'Rank', { align: 'right', tooltipKey: 'Rank' })}
                <th className="fc-cmp-th-plain">Status</th>
                <th className="fc-cmp-th-plain">Notes</th>
              </tr>
            </thead>
            <tbody>
              {testedRows.map((row) => renderRow(row, false))}

              {untestedRows.length > 0 ? (
                <tr className="fc-cmp-collapse-row">
                  <td colSpan={colCount}>
                    <button
                      type="button"
                      className="fc-cmp-collapse-btn"
                      aria-expanded={showUntested}
                      onClick={() => setShowUntested((prev) => !prev)}
                    >
                      <span className="fc-cmp-collapse-left">
                        {showUntested ? <ChevronDown size={15} /> : <ChevronRight size={15} />}
                        <span className="fc-cmp-collapse-count">{untestedLabel}</span>
                        <span className="fc-cmp-collapse-hint">
                          {showUntested ? 'Hide' : 'Show'}
                        </span>
                      </span>
                    </button>
                  </td>
                </tr>
              ) : null}

              {showUntested ? untestedRows.map((row) => renderRow(row, true)) : null}
            </tbody>
          </table>
        </div>
      )}
    </VStack>
  );
}
