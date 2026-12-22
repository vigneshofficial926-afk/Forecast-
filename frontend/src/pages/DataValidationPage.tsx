import { useEffect, useMemo, useState } from 'react';
import { AlertDialog } from '@astryxdesign/core/AlertDialog';
import { Badge } from '@astryxdesign/core/Badge';
import { Banner } from '@astryxdesign/core/Banner';
import { Button } from '@astryxdesign/core/Button';
import { Card } from '@astryxdesign/core/Card';
import { CheckboxInput } from '@astryxdesign/core/CheckboxInput';
import { Divider } from '@astryxdesign/core/Divider';
import { EmptyState } from '@astryxdesign/core/EmptyState';
import { Heading } from '@astryxdesign/core/Heading';
import { HStack } from '@astryxdesign/core/HStack';
import { Selector } from '@astryxdesign/core/Selector';
import { Table } from '@astryxdesign/core/Table';
import { Tab, TabList } from '@astryxdesign/core/TabList';
import { Text } from '@astryxdesign/core/Text';
import { VStack } from '@astryxdesign/core/VStack';
import { AlertTriangle, ArrowLeft, ArrowRight, CheckCircle2, RefreshCw, RotateCcw } from 'lucide-react';
import { fetchValidation, rerunValidation } from '../api/client';
import { KpiCard } from '../components/KpiCard';
import type { SessionSummary, ValidationResponse } from '../types/api';
import { formatCount } from '../utils/numberFormat';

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
  const [isResetDialogOpen, setIsResetDialogOpen] = useState(false);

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
        description="Upload a sales file in Actuals analysis before running validation."
        actions={<Button label="Go to actuals analysis" variant="primary" onClick={onBackToActuals} />}
      />
    );
  }

  const counts = validation?.counts ?? {};
  const duplicatesCount = counts.duplicates ?? 0;
  const invalidDatesCount = (counts.missing_dates ?? 0) + (counts.invalid_dates ?? 0);
  const nullQtyCount = counts.null_quantities ?? 0;
  const negativeQtyCount = counts.negative_quantities ?? 0;
  const missingPeriodsCount = counts.missing_periods ?? 0;
  const outliersCount = counts.outliers ?? 0;

  const hasPolicyChanges = Boolean(
    validation &&
      (frequency !== validation.policies.frequency ||
        negativePolicy !== validation.policies.negative_policy ||
        duplicatePolicy !== validation.policies.duplicate_policy ||
        fillMissing !== validation.policies.fill_missing),
  );

  const hasAnyTabItems =
    flaggedRowsWithId.length > 0 || issuesWithId.length > 0 || missingWithId.length > 0;

  useEffect(() => {
    if (!hasAnyTabItems) return;
    if (activeTab === 'flagged' && flaggedRowsWithId.length === 0) {
      if (issuesWithId.length > 0) setActiveTab('issues');
      else if (missingWithId.length > 0) setActiveTab('missing');
    } else if (activeTab === 'issues' && issuesWithId.length === 0) {
      if (flaggedRowsWithId.length > 0) setActiveTab('flagged');
      else if (missingWithId.length > 0) setActiveTab('missing');
    } else if (activeTab === 'missing' && missingWithId.length === 0) {
      if (flaggedRowsWithId.length > 0) setActiveTab('flagged');
      else if (issuesWithId.length > 0) setActiveTab('issues');
    }
  }, [hasAnyTabItems, activeTab, flaggedRowsWithId.length, issuesWithId.length, missingWithId.length]);

  const hasIssuesOrWarnings =
    !validation?.is_valid ||
    (validation?.invalid_rows ?? 0) > 0 ||
    hasAnyTabItems;

  return (
    <VStack gap={4} className="fc-page-container">
      <VStack gap={1}>
        <HStack hAlign="between" vAlign="center" wrap="wrap" gap={3}>
          <Heading level={1} weight="bold">
            Data validation
          </Heading>
          {validation && !validation.is_valid ? (
            <Badge label="Needs attention" variant="warning" />
          ) : null}
        </HStack>
        <Text type="supporting" size="sm" color="secondary">
          Check dates, duplicates, missing periods, and anomalies before forecasting.
        </Text>
        <Divider />
      </VStack>

      {error ? <Banner status="error" title="Validation error" description={error} /> : null}

      {validation ? (
        <>
          {/* Grouped Record Overview (2) + Compact Issue Counts Grid (6) */}
          <VStack gap={3}>
            <div className="fc-val-overview-grid">
              <KpiCard
                label="Total records"
                value={formatCount(validation.total_rows)}
                sublabel="Uploaded rows"
              />
              <KpiCard
                label="Valid records"
                value={formatCount(validation.valid_rows)}
                valueTone={validation.invalid_rows > 0 ? 'warning' : 'positive'}
                sublabel={
                  validation.invalid_rows > 0
                    ? `${formatCount(validation.invalid_rows)} flagged of ${formatCount(validation.total_rows)}`
                    : 'All rows ready'
                }
              />
            </div>

            <div className="fc-val-issues-grid">
              <KpiCard
                label="Duplicates"
                value={formatCount(duplicatesCount)}
                valueTone={duplicatesCount > 0 ? 'warning' : 'muted'}
              />
              <KpiCard
                label="Invalid dates"
                value={formatCount(invalidDatesCount)}
                valueTone={invalidDatesCount > 0 ? 'negative' : 'muted'}
              />
              <KpiCard
                label="Null quantity"
                value={formatCount(nullQtyCount)}
                valueTone={nullQtyCount > 0 ? 'negative' : 'muted'}
              />
              <KpiCard
                label="Negative quantity"
                value={formatCount(negativeQtyCount)}
                valueTone={negativeQtyCount > 0 ? 'negative' : 'muted'}
              />
              <KpiCard
                label="Missing periods"
                value={formatCount(missingPeriodsCount)}
                valueTone={missingPeriodsCount > 0 ? 'warning' : 'muted'}
              />
              <KpiCard
                label="Outliers"
                value={formatCount(outliersCount)}
                valueTone={outliersCount > 0 ? 'warning' : 'muted'}
                sublabel="Kept in data"
              />
            </div>
          </VStack>

          {/* Slim Status Line */}
          {validation.summary_messages.length > 0 || validation ? (
            <div
              className={`fc-val-status-line ${
                hasIssuesOrWarnings ? 'fc-val-status-warn' : 'fc-val-status-pass'
              }`}
              role="status"
            >
              {hasIssuesOrWarnings ? (
                <AlertTriangle size={16} style={{ flexShrink: 0 }} />
              ) : (
                <CheckCircle2 size={16} style={{ flexShrink: 0 }} />
              )}
              <span>
                {validation.summary_messages.length > 0
                  ? validation.summary_messages.join(' · ')
                  : hasIssuesOrWarnings
                    ? 'Review flagged issues before continuing.'
                    : 'All validation checks passed.'}
              </span>
            </div>
          ) : null}

          {/* Validation Rules */}
          <Card padding={4}>
            <VStack gap={3}>
              <HStack hAlign="between" vAlign="center" wrap="wrap" gap={2}>
                <Heading level={3} weight="semibold">
                  Validation rules
                </Heading>
                {hasPolicyChanges ? (
                  <Badge label="Unsaved changes" variant="warning" />
                ) : null}
              </HStack>

              <div className="fc-val-policy-grid">
                <Selector
                  label="Frequency"
                  value={frequency}
                  onChange={(v) => setFrequency(v as 'Weekly' | 'Monthly')}
                  options={[
                    { value: 'Weekly', label: 'Weekly' },
                    { value: 'Monthly', label: 'Monthly' },
                  ]}
                  width="100%"
                />
                <Selector
                  label="Negative quantities"
                  value={negativePolicy}
                  onChange={(v) => setNegativePolicy(v as 'exclude' | 'zero' | 'keep')}
                  options={[
                    { value: 'exclude', label: 'Exclude negative records' },
                    { value: 'zero', label: 'Set negatives to 0' },
                    { value: 'keep', label: 'Keep negative quantities' },
                  ]}
                  width="100%"
                />
                <Selector
                  label="Duplicates"
                  value={duplicatePolicy}
                  onChange={(v) => setDuplicatePolicy(v as 'aggregate' | 'keep_last' | 'drop')}
                  options={[
                    { value: 'aggregate', label: 'Sum duplicates' },
                    { value: 'keep_last', label: 'Keep last row' },
                    { value: 'drop', label: 'Remove duplicate rows' },
                  ]}
                  width="100%"
                />
                <div className="fc-val-checkbox-cell">
                  <CheckboxInput
                    label="Fill missing periods with 0"
                    value={fillMissing}
                    onChange={setFillMissing}
                  />
                </div>
              </div>

              <HStack gap={3} vAlign="center" wrap="wrap">
                <Button
                  label="Apply rules"
                  variant={hasPolicyChanges ? 'primary' : 'secondary'}
                  size="sm"
                  icon={<RefreshCw size={14} />}
                  isLoading={isLoading}
                  onClick={() => void handleRerun(false)}
                />
                <Button
                  label="Reset edits"
                  variant="secondary"
                  size="sm"
                  icon={<RotateCcw size={14} />}
                  isDisabled={isLoading}
                  onClick={() => setIsResetDialogOpen(true)}
                />
              </HStack>
            </VStack>
          </Card>

          {/* Inspection Tabs (shown only when there are items) or One Compact Empty State */}
          {!hasAnyTabItems ? (
            <Card padding={4}>
              <EmptyState
                isCompact
                title="No validation issues or missing periods"
                description="All records passed date, product, and quantity checks."
              />
            </Card>
          ) : (
            <Card padding={4}>
              <VStack gap={3}>
                <TabList value={activeTab} onChange={setActiveTab} hasDivider>
                <Tab
                  value="flagged"
                  label={`Flagged rows (${flaggedRowsWithId.length})`}
                />
                <Tab
                  value="issues"
                  label={`All issues (${issuesWithId.length})`}
                />
                <Tab
                  value="missing"
                  label={`Missing periods (${missingWithId.length})`}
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
          )}
        </>
      ) : null}

      <div className="fc-sticky-action-bar">
        <Button
          label="Back"
          variant="secondary"
          icon={<ArrowLeft size={15} />}
          onClick={onBackToActuals}
        />
        <Button
          label="Continue to forecast configuration"
          variant="primary"
          endContent={<ArrowRight size={15} />}
          isDisabled={!validation?.is_valid}
          onClick={onContinueToConfig}
        />
      </div>

      <AlertDialog
        isOpen={isResetDialogOpen}
        onOpenChange={setIsResetDialogOpen}
        title="Reset data corrections?"
        description="This will revert all inline cell edits and record exclusions back to your originally uploaded dataset."
        cancelLabel="Cancel"
        actionLabel="Reset corrections"
        actionVariant="destructive"
        isActionLoading={isLoading}
        onAction={async () => {
          await handleRerun(true);
          setIsResetDialogOpen(false);
        }}
      />
    </VStack>
  );
}
