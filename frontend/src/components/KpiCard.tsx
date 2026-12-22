import type { ReactNode } from 'react';
import { Badge } from '@astryxdesign/core/Badge';
import { Card } from '@astryxdesign/core/Card';
import { HStack } from '@astryxdesign/core/HStack';
import { Text } from '@astryxdesign/core/Text';
import { VStack } from '@astryxdesign/core/VStack';

interface KpiCardProps {
  label: string;
  value: ReactNode;
  sublabel?: string;
  badgeLabel?: string;
  badgeVariant?: 'neutral' | 'info' | 'success' | 'warning' | 'error';
  valueTone?: 'default' | 'positive' | 'negative' | 'warning' | 'muted';
  cardTone?: 'default' | 'muted' | 'warning' | 'danger';
}

export function KpiCard({
  label,
  value,
  sublabel,
  badgeLabel,
  badgeVariant = 'neutral',
  valueTone = 'default',
  cardTone = 'default',
}: KpiCardProps) {
  const toneClass =
    valueTone === 'positive'
      ? 'fc-kpi-value fc-kpi-value-positive'
      : valueTone === 'negative'
        ? 'fc-kpi-value fc-kpi-value-negative'
        : valueTone === 'warning'
          ? 'fc-kpi-value fc-kpi-value-warning'
          : valueTone === 'muted'
            ? 'fc-kpi-value fc-kpi-value-muted'
            : 'fc-kpi-value';

  const wrapperClass =
    cardTone === 'muted'
      ? 'fc-kpi-card-muted'
      : cardTone === 'warning'
        ? 'fc-kpi-card-warning'
        : cardTone === 'danger'
          ? 'fc-kpi-card-danger'
          : undefined;

  return (
    <div className={wrapperClass}>
      <Card padding={3}>
        <VStack gap={1}>
          <HStack hAlign="between" vAlign="center" gap={2}>
            <span className="fc-kpi-label">{label}</span>
            {badgeLabel ? <Badge label={badgeLabel} variant={badgeVariant} /> : null}
          </HStack>
          <div className={toneClass}>{value}</div>
          {sublabel ? (
            <Text type="supporting" size="xsm" color="secondary">
              <span className="fc-kpi-sublabel">{sublabel}</span>
            </Text>
          ) : null}
        </VStack>
      </Card>
    </div>
  );
}
