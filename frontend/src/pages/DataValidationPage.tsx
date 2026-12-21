import { useEffect, useMemo, useState } from 'react';
import { Badge } from '@astryxdesign/core/Badge';
import { Banner } from '@astryxdesign/core/Banner';
import { Button } from '@astryxdesign/core/Button';
import { Card } from '@astryxdesign/core/Card';
import { CheckboxInput } from '@astryxdesign/core/CheckboxInput';
import { Divider } from '@astryxdesign/core/Divider';
import { EmptyState } from '@astryxdesign/core/EmptyState';
import { Grid } from '@astryxdesign/core/Grid';
import { Heading } from '@astryxdesign/core/Heading';
import { HStack } from '@astryxdesign/core/HStack';
import { Selector } from '@astryxdesign/core/Selector';
import { Table } from '@astryxdesign/core/Table';
import { Tab, TabList } from '@astryxdesign/core/TabList';
import { Text } from '@astryxdesign/core/Text';
import { VStack } from '@astryxdesign/core/VStack';
import { ArrowLeft, ArrowRight, RefreshCw, RotateCcw } from 'lucide-react';
import { fetchValidation, rerunValidation } from '../api/client';
import { KpiCard } from '../components/KpiCard';
import type { SessionSummary, ValidationResponse } from '../types/api';

interface DataValidationPageProps {
  summary: SessionSummary | null;
  onSessionUpdated: (summary: SessionSummary) => void;
  onBackToActuals: () => void;
  onContinueToConfig: () => void;
}

export function DataValidationPage({
  summary,
  onSessionUpdated,
  onBackToActuals,
  onContinueToConfig,
}: DataValidationPageProps) {
  const [validation, setValidation] = useState<ValidationResponse | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [frequency, setFrequency] = useState<'Weekly' | 'Monthly'>('Weekly');
  const [negativePolicy, setNegativePolicy] = useState<'exclude' | 'zero' | 'keep'>('exclude');
  const [duplicatePolicy, setDuplicatePolicy] = useState<'aggregate' | 'keep_last' | 'drop'>('aggregate');
  const [fillMissing, setFillMissing] = useState(true);

  const [activeTab, setActiveTab] = useState<string>('flagged');

  // Inline correction state keyed by _source_row
  const [rowEdits, setRowEdits] = useState<Record<number, Record<string, any>>>({});
  const [excludeRows, setExcludeRows] = useState<number[]>([]);
  const [confirmExclude, setConfirmExclude] = useState(false);

  const syncFromValidation = (res: ValidationResponse) => {
    setValidation(res);
    setFrequency(res.policies.frequency);
    setNegativePolicy(res.policies.negative_policy);
    setDuplicatePolicy(res.policies.duplicate_policy);
    setFillMissing(res.policies.fill_missing);
    setRowEdits({});
    setExcludeRows([]);
    setConfirmExclude(false);
    onSessionUpdated(res.summary);
  };

  useEffect(() => {
    if (!summary) return;
    let cancelled = false;
    const load = async () => {
      setIsLoading(true);
      setError(null);
      try {
        const res = await fetchValidation(summary.session_id);
        if (!cancelled) {
          setValidation(res);
          setFrequency(res.policies.frequency);
          setNegativePolicy(res.policies.negative_policy);
          setDuplicatePolicy(res.policies.duplicate_policy);
          setFillMissing(res.policies.fill_missing);
        }
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : 'Failed to load validation report.');
      } finally {
        if (!cancelled) setIsLoading(false);
      }
    };
    load();
    return () => {
      cancelled = true;
    };
  }, [summary?.session_id]);

  const handleRerun = async (resetToOriginal = false) => {
    if (!summary) return;
    if (!resetToOriginal && excludeRows.length > 0 && !confirmExclude) {
      setError('Please check the confirmation box before excluding flagged records.');
      return;
    }

    setIsLoading(true);
    setError(null);
    try {
      const editsPayload = Object.entries(rowEdits).map(([srcRow, changes]) => ({
        _source_row: Number(srcRow),
        ...changes,
      }));
      const res = await rerunValidation({
        session_id: summary.session_id,
        frequency,
        negative_policy: negativePolicy,
        duplicate_policy: duplicatePolicy,
        fill_missing: fillMissing,
        edits: resetToOriginal ? [] : editsPayload,
        exclude_rows: resetToOriginal ? [] : excludeRows,
        reset_to_original: resetToOriginal,
      });
      syncFromValidation(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to rerun validation.');
    } finally {
      setIsLoading(false);
    }
  };

  const updateRowEdit = (sourceRow: number, field: string, value: string) => {
    setRowEdits((prev) => ({
      ...prev,
      [sourceRow]: {
        ...(prev[sourceRow] || {}),
        [field]: value,
      },
    }));
  };

  const toggleExcludeRow = (sourceRow: number, checked: boolean) => {
    setExcludeRows((prev) => {
      if (checked) return prev.includes(sourceRow) ? prev : [...prev, sourceRow];
      return prev.filter((r) => r !== sourceRow);
    });
  };

  const flaggedRowsWithId = useMemo((): Array<Record<string, any>> =>
    (validation?.flagged_rows ?? []).map((r, i) => ({
      ...r,
      __id: String(r._source_row ?? i),
    })),
  [validation?.flagged_rows]);

  const issuesWithId = useMemo((): Array<Record<string, any>> =>
    (validation?.issues ?? []).map((r, i) => ({
      ...r,
      __id: String(i),
    })),
  [validation?.issues]);

  const missingWithId = useMemo((): Array<Record<string, any>> =>
    (validation?.missing_periods ?? []).map((r, i) => ({
      ...r,
      __id: String(i),
    })),
  [validation?.missing_periods]);

  if (!summary) {
    return (
      <EmptyState
        title="No actuals loaded yet"
        description="Upload a historical sales dataset in Stage 1 before running data validation."
        actions={<Button label="Go to Actuals Analysis" variant="primary" onClick={onBackToActuals} />}
      />
    );
  }

  const counts = validation?.counts ?? {};

  return (
    <VStack gap={5} className="fc-page-container">
      <VStack gap={2}>
        <HStack hAlign="between" vAlign="center" wrap="wrap" gap={3}>
          <Heading level={1} weight="bold">
            Stage 2 · Data Validation
          </Heading>
          <Badge
            label={validation?.is_valid ? 'Validation Passed' : 'Review Required'}
            variant={validation?.is_valid ? 'success' : 'warning'}
          />
        </HStack>
        <Text type="supporting" color="secondary">
          Audit dates, duplicates, missing periods, and anomalies. Correct or confirm exclusions before configuring statistical models.
        </Text>
      </VStack>
      <Divider />

      {error ? <Banner status="error" title="Validation error" description={error} /> : null}

      {validation ? (
        <>
          {/* Summary KPI Grid */}
          <Grid columns={{ minWidth: 165 }} gap={3}>
            <KpiCard label="Total Records" value={validation.total_rows.toLocaleString()} />
            <KpiCard
              label="Valid Records"
              value={validation.valid_rows.toLocaleString()}
              badgeLabel={validation.invalid_rows === 0 ? 'Clean' : `${validation.invalid_rows} flagged`}
              badgeVariant={validation.invalid_rows === 0 ? 'success' : 'warning'}
            />
            <KpiCard label="Duplicates" value={String(counts.duplicates ?? 0)} />
            <KpiCard
              label="Missing / Invalid Dates"
              value={String((counts.missing_dates ?? 0) + (counts.invalid_dates ?? 0))}
            />
            <KpiCard label="Null Quantities" value={String(counts.null_quantities ?? 0)} />
            <KpiCard label="Negative Quantities" value={String(counts.negative_quantities ?? 0)} />
            <KpiCard label="Missing Periods" value={String(counts.missing_periods ?? 0)} />
            <KpiCard
              label="Potential Outliers"
              value={String(counts.outliers ?? 0)}
              sublabel="Preserved automatically"
            />
          </Grid>

          {/* Summary Messages */}
          {validation.summary_messages.length > 0 ? (
            <VStack gap={2}>
              {validation.summary_messages.map((msg, idx) => (
                <Banner
                  key={idx}
                  status={validation.is_valid ? 'info' : 'warning'}
                  title={msg}
                />
              ))}
            </VStack>
          ) : null}

          {/* Validation Policies */}
          <Card padding={5} elevation="low">
            <VStack gap={4}>
              <Heading level={3} weight="semibold">
                Validation & Aggregation Policies
              </Heading>
              <Grid columns={{ minWidth: 210 }} gap={3} align="end">
                <Selector
                  label="Planning Frequency"
                  value={frequency}
                  onChange={(v) => setFrequency(v as 'Weekly' | 'Monthly')}
                  options={[
                    { value: 'Weekly', label: 'Weekly' },
                    { value: 'Monthly', label: 'Monthly' },
                  ]}
                  width="100%"
                />
                <Selector
                  label="Negative Quantity Handling"
                  value={negativePolicy}
                  onChange={(v) => setNegativePolicy(v as 'exclude' | 'zero' | 'keep')}
                  options={[
                    { value: 'exclude', label: 'Exclude negative records' },
                    { value: 'zero', label: 'Clamp negative values to 0' },
                    { value: 'keep', label: 'Keep negative quantities' },
                  ]}
                  width="100%"
                />
                <Selector
                  label="Duplicate Record Handling"
                  value={duplicatePolicy}
                  onChange={(v) => setDuplicatePolicy(v as 'aggregate' | 'keep_last' | 'drop')}
                  options={[
                    { value: 'aggregate', label: 'Aggregate (sum duplicates)' },
                    { value: 'keep_last', label: 'Keep last occurrence' },
                    { value: 'drop', label: 'Drop all duplicate rows' },
                  ]}
                  width="100%"
                />
                <CheckboxInput
                  label="Fill missing time periods with 0"
                  value={fillMissing}
                  onChange={setFillMissing}
                />
              </Grid>

              <HStack gap={3} wrap="wrap">
                <Button
                  label="Rerun Validation"
                  variant="primary"
                  icon={<RefreshCw size={15} />}
                  isLoading={isLoading}
                  onClick={() => void handleRerun(false)}
                />
                <Button
                  label="Reset Data Corrections"
                  variant="secondary"
                  icon={<RotateCcw size={15} />}
                  isDisabled={isLoading}
                  onClick={() => void handleRerun(true)}
                />
              </HStack>
            </VStack>
          </Card>

          {/* Inspection Tabs */}
          <Card padding={5} elevation="low">
            <VStack gap={4}>
              <TabList value={activeTab} onChange={setActiveTab} hasDivider>
                <Tab
                  value="flagged"
                  label={`Flagged Records (${flaggedRowsWithId.length})`}
                />
                <Tab
                  value="issues"
                  label={`All Validation Issues (${issuesWithId.length})`}
                />
                <Tab
                  value="missing"
                  label={`Missing Time Periods (${missingWithId.length})`}
                />
              </TabList>

              {activeTab === 'flagged' ? (
                flaggedRowsWithId.length === 0 ? (
                  <EmptyState
                    isCompact
                    title="No flagged records found"
                    description="All uploaded rows passed date, identifier, and quantity validation checks."
                  />
                ) : (
                  <VStack gap={3}>
                    <div className="fc-frozen-table">
                      <Table
                        data={flaggedRowsWithId}
                        idKey="__id"
                        density="compact"
                        hasHover
                        columns={[
                          {
                            key: '_source_row',
                            header: 'Row #',
                            renderCell: (row) => (
                              <Text type="code" size="xsm" hasTabularNumbers>
                                {String(row._source_row ?? '')}
                              </Text>
                            ),
                          },
                          {
                            key: 'Flagged Issues',
                            header: 'Issue(s)',
                            renderCell: (row) => (
                              <Badge label={String(row['Flagged Issues'] ?? 'Issue')} variant="warning" />
                            ),
                          },
                          {
                            key: 'Date',
                            header: 'Date (Edit)',
                            renderCell: (row) => {
                              const src = Number(row._source_row);
                              const edited = rowEdits[src]?.Date ?? row.Date ?? '';
                              return (
                                <input
                                  type="text"
                                  className="fc-inline-edit-input"
                                  value={String(edited)}
                                  onChange={(e) => updateRowEdit(src, 'Date', e.target.value)}
                                />
                              );
                            },
                          },
                          {
                            key: 'Product ID',
                            header: 'Product ID (Edit)',
                            renderCell: (row) => {
                              const src = Number(row._source_row);
                              const edited = rowEdits[src]?.['Product ID'] ?? row['Product ID'] ?? '';
                              return (
                                <input
                                  type="text"
                                  className="fc-inline-edit-input"
                                  value={String(edited)}
                                  onChange={(e) => updateRowEdit(src, 'Product ID', e.target.value)}
                                />
                              );
                            },
                          },
                          {
                            key: 'Location ID',
                            header: 'Location (Edit)',
                            renderCell: (row) => {
                              const src = Number(row._source_row);
                              const edited = rowEdits[src]?.['Location ID'] ?? row['Location ID'] ?? '';
                              return (
                                <input
                                  type="text"
                                  className="fc-inline-edit-input"
                                  value={String(edited)}
                                  onChange={(e) => updateRowEdit(src, 'Location ID', e.target.value)}
                                />
                              );
                            },
                          },
                          {
                            key: 'Actual Sales Quantity',
                            header: 'Quantity (Edit)',
                            renderCell: (row) => {
                              const src = Number(row._source_row);
                              const edited =
                                rowEdits[src]?.['Actual Sales Quantity'] ??
                                row['Actual Sales Quantity'] ??
                                '';
                              return (
                                <input
                                  type="text"
                                  className="fc-inline-edit-input"
                                  value={String(edited)}
                                  onChange={(e) =>
                                    updateRowEdit(src, 'Actual Sales Quantity', e.target.value)
                                  }
                                />
                              );
                            },
                          },
                          {
                            key: 'Exclude',
                            header: 'Exclude',
                            renderCell: (row) => {
                              const src = Number(row._source_row);
                              return (
                                <CheckboxInput
                                  label={`Exclude row ${src}`}
                                  isLabelHidden
                                  value={excludeRows.includes(src)}
                                  onChange={(checked) => toggleExcludeRow(src, checked)}
                                />
                              );
                            },
                          },
                        ]}
                      />
                    </div>

                    <HStack hAlign="between" vAlign="center" wrap="wrap" gap={3}>
                      <CheckboxInput
                        label={`Confirm excluding ${excludeRows.length} selected record(s)`}
                        value={confirmExclude}
                        isDisabled={excludeRows.length === 0}
                        onChange={setConfirmExclude}
                      />
                      <Button
                        label="Apply Edits & Rerun Validation"
                        variant="primary"
                        isLoading={isLoading}
                        onClick={() => void handleRerun(false)}
                      />
                    </HStack>
                  </VStack>
                )
              ) : null}

              {activeTab === 'issues' ? (
                issuesWithId.length === 0 ? (
                  <EmptyState
                    isCompact
                    title="No validation issues"
                    description="Your dataset has zero recorded validation warnings or errors."
                  />
                ) : (
                  <div className="fc-frozen-table">
                    <Table
                      data={issuesWithId}
                      idKey="__id"
                      density="compact"
                      isStriped
                      columns={[
                        { key: 'Source Row', header: 'Row #' },
                        { key: 'Issue Type', header: 'Issue Type' },
                        { key: 'Severity', header: 'Severity' },
                        { key: 'Product ID', header: 'Product ID' },
                        { key: 'Location ID', header: 'Location ID' },
                        { key: 'Details', header: 'Details' },
                      ]}
                    />
                  </div>
                )
              ) : null}

              {activeTab === 'missing' ? (
                missingWithId.length === 0 ? (
                  <EmptyState
                    isCompact
                    title="No missing time periods"
                    description="Every Product + Location time series has continuous periods."
                  />
                ) : (
                  <div className="fc-frozen-table">
                    <Table
                      data={missingWithId}
                      idKey="__id"
                      density="compact"
                      isStriped
                      columns={Object.keys(missingWithId[0])
                        .filter((k) => k !== '__id')
                        .map((col) => ({ key: col, header: col }))}
                    />
                  </div>
                )
              ) : null}
            </VStack>
          </Card>
        </>
      ) : null}

      <HStack hAlign="between" vAlign="center" wrap="wrap" gap={3}>
        <Button
          label="Back to Actuals Analysis"
          variant="secondary"
          icon={<ArrowLeft size={15} />}
          onClick={onBackToActuals}
        />
        <Button
          label="Continue to Forecast Configuration"
          variant="primary"
          endContent={<ArrowRight size={15} />}
          isDisabled={!validation?.is_valid}
          onClick={onContinueToConfig}
        />
      </HStack>
    </VStack>
  );
}
