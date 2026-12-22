import { Button } from '@astryxdesign/core/Button';
import { Divider } from '@astryxdesign/core/Divider';
import { HStack } from '@astryxdesign/core/HStack';
import { ProgressBar } from '@astryxdesign/core/ProgressBar';
import {
  SideNav,
  SideNavHeading,
  SideNavItem,
  SideNavSection,
} from '@astryxdesign/core/SideNav';
import { StatusDot } from '@astryxdesign/core/StatusDot';
import { Text } from '@astryxdesign/core/Text';
import { VStack } from '@astryxdesign/core/VStack';
import {
  BarChart3,
  Check,
  Lock,
  ShieldCheck,
  SlidersHorizontal,
  TrendingUp,
} from 'lucide-react';
import type { SessionSummary, WorkflowStageId } from '../types/api';

export interface StageDefinition {
  id: WorkflowStageId;
  step: number;
  label: string;
}

export const WORKFLOW_STAGES: StageDefinition[] = [
  { id: 'actuals', step: 1, label: 'Actuals analysis' },
  { id: 'validation', step: 2, label: 'Data validation' },
  { id: 'config', step: 3, label: 'Forecast configuration' },
  { id: 'results', step: 4, label: 'Forecast results' },
];

interface SidebarNavProps {
  activeStage: WorkflowStageId;
  onSelectStage: (stage: WorkflowStageId) => void;
  summary: SessionSummary | null;
  validationReviewed: boolean;
  resultsViewed: boolean;
  version: string;
  onResetWorkflow: () => void;
}

export function SidebarNav({
  activeStage,
  onSelectStage,
  summary,
  validationReviewed,
  resultsViewed,
  version,
  onResetWorkflow,
}: SidebarNavProps) {
  const actualsDone = Boolean(summary?.stage_status.actuals_complete);
  const validationReady = Boolean(summary?.stage_status.validation_complete);
  const validationDone = actualsDone && validationReady && validationReviewed;
  const forecastDone = Boolean(summary?.stage_status.forecast_complete);
  const resultsDone = forecastDone && resultsViewed;

  const stageState = (id: WorkflowStageId): 'complete' | 'active' | 'ready' | 'locked' => {
    const isComplete =
      (id === 'actuals' && actualsDone) ||
      (id === 'validation' && validationDone) ||
      (id === 'config' && forecastDone) ||
      (id === 'results' && resultsDone);

    const isUnlocked =
      id === 'actuals' ||
      (id === 'validation' && actualsDone) ||
      (id === 'config' && validationReady) ||
      (id === 'results' && forecastDone);

    if (activeStage === id) return 'active';
    if (isComplete) return 'complete';
    if (isUnlocked) return 'ready';
    return 'locked';
  };

  const stageIcon = (id: WorkflowStageId) => {
    switch (id) {
      case 'actuals':
        return <BarChart3 size={16} />;
      case 'validation':
        return <ShieldCheck size={16} />;
      case 'config':
        return <SlidersHorizontal size={16} />;
      case 'results':
        return <TrendingUp size={16} />;
    }
  };

  const stageStatusIndicator = (state: 'complete' | 'active' | 'ready' | 'locked') => {
    if (state === 'complete') {
      return <Check size={14} color="var(--fc-success)" />;
    }
    if (state === 'active') {
      return <StatusDot variant="accent" label="Current" />;
    }
    if (state === 'locked') {
      return <Lock size={13} />;
    }
    return null;
  };

  const completedCount = [
    actualsDone,
    validationDone,
    forecastDone,
    resultsDone,
  ].filter(Boolean).length;

  return (
    <SideNav
      collapsible
      className="fc-sidebar"
      header={
        <SideNavHeading
          heading="Forecastr"
          subheading="Demand forecasting"
        />
      }
      topContent={
        <VStack gap={2} paddingInline={2} paddingBlockEnd={2}>
          {completedCount === WORKFLOW_STAGES.length ? (
            <HStack hAlign="between" vAlign="center">
              <Text type="supporting" size="xsm" color="secondary" weight="medium">
                Progress
              </Text>
              <Text type="supporting" size="xsm" color="secondary" weight="semibold">
                Complete
              </Text>
            </HStack>
          ) : (
            <>
              <HStack hAlign="between" vAlign="center">
                <Text type="supporting" size="xsm" color="secondary" weight="medium">
                  Progress
                </Text>
                <Text type="supporting" size="xsm" color="primary" weight="semibold" hasTabularNumbers>
                  {completedCount} of {WORKFLOW_STAGES.length} ·{' '}
                  {Math.round((completedCount / WORKFLOW_STAGES.length) * 100)}%
                </Text>
              </HStack>
              <ProgressBar
                label="Workflow progress"
                isLabelHidden
                value={completedCount}
                max={WORKFLOW_STAGES.length}
                variant="accent"
              />
            </>
          )}
        </VStack>
      }
      footer={
        <VStack gap={2} paddingInline={2} paddingBlock={2}>
          <Divider />
          <HStack hAlign="between" vAlign="center">
            <Text type="supporting" size="xsm" color="secondary">
              Last refresh
            </Text>
            <Text type="supporting" size="xsm" color="secondary" hasTabularNumbers>
              {summary?.last_refresh || '—'}
            </Text>
          </HStack>
          <Button
            label="Reset workflow"
            variant="secondary"
            size="sm"
            width="100%"
            isDisabled={!summary}
            onClick={onResetWorkflow}
          />
          <div className="fc-sidebar-version">v{version}</div>
        </VStack>
      }
    >
      <SideNavSection title="Workflow">
        {WORKFLOW_STAGES.map((stage) => {
          const state = stageState(stage.id);
          return (
            <SideNavItem
              key={stage.id}
              label={`${stage.step}. ${stage.label}`}
              icon={stageIcon(stage.id)}
              isSelected={activeStage === stage.id}
              isDisabled={state === 'locked'}
              endContent={stageStatusIndicator(state)}
              onClick={() => {
                if (state !== 'locked') {
                  onSelectStage(stage.id);
                }
              }}
            />
          );
        })}
      </SideNavSection>
    </SideNav>
  );
}
