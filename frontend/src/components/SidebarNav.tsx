import { Badge } from '@astryxdesign/core/Badge';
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
  CheckCircle2,
  CircleDot,
  Lock,
  RotateCcw,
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
  { id: 'actuals', step: 1, label: 'Actuals Analysis' },
  { id: 'validation', step: 2, label: 'Data Validation' },
  { id: 'config', step: 3, label: 'Forecast Configuration' },
  { id: 'results', step: 4, label: 'Forecast Results' },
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
      return <CheckCircle2 size={15} color="var(--color-text-success, #16a34a)" />;
    }
    if (state === 'active') {
      return <CircleDot size={15} color="var(--color-accent)" />;
    }
    if (state === 'locked') {
      return <Lock size={14} />;
    }
    return <StatusDot variant="neutral" label="Ready" />;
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
      header={
        <SideNavHeading
          heading="Forecastr"
          subheading="Statistical Demand Planning"
          icon={<TrendingUp size={20} />}
          headerEndContent={<Badge label="MVP" variant="info" />}
        />
      }
      topContent={
        <VStack gap={2} paddingInline={2} paddingBlockEnd={2}>
          <HStack hAlign="between" vAlign="center">
            <Text type="supporting" size="xsm" color="secondary" weight="medium">
              Workflow Progress
            </Text>
            <Text type="supporting" size="xsm" color="primary" weight="semibold" hasTabularNumbers>
              {completedCount} of 4 · {Math.round((completedCount / 4) * 100)}%
            </Text>
          </HStack>
          <ProgressBar
            label="Workflow progress"
            isLabelHidden
            value={completedCount}
            max={4}
            variant={completedCount === 4 ? 'success' : 'accent'}
          />
        </VStack>
      }
      footer={
        <VStack gap={2} paddingInline={2} paddingBlock={2}>
          <Divider />
          <VStack gap={1}>
            <HStack hAlign="between" vAlign="center">
              <Text type="supporting" size="xsm" color="secondary">
                Version
              </Text>
              <Text type="code" size="xsm" color="secondary">
                v{version}
              </Text>
            </HStack>
            <HStack hAlign="between" vAlign="center">
              <Text type="supporting" size="xsm" color="secondary">
                Last refresh
              </Text>
              <Text type="supporting" size="xsm" color="secondary" hasTabularNumbers>
                {summary?.last_refresh || 'Not loaded'}
              </Text>
            </HStack>
          </VStack>
          <Button
            label="Reset workflow"
            variant="secondary"
            size="sm"
            width="100%"
            icon={<RotateCcw size={14} />}
            isDisabled={!summary}
            onClick={onResetWorkflow}
          />
        </VStack>
      }
    >
      <SideNavSection title="Planning Stages">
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
