import { Badge } from '@astryxdesign/core/Badge';
import { Card } from '@astryxdesign/core/Card';
import { Heading } from '@astryxdesign/core/Heading';
import { HStack } from '@astryxdesign/core/HStack';
import { Text } from '@astryxdesign/core/Text';
import { VStack } from '@astryxdesign/core/VStack';

interface KpiCardProps {
  label: string;
  value: string;
  sublabel?: string;
  badgeLabel?: string;
  badgeVariant?: 'neutral' | 'info' | 'success' | 'warning' | 'error';
}

export function KpiCard({
  label,
  value,
  sublabel,
  badgeLabel,
  badgeVariant = 'neutral',
}: KpiCardProps) {
  return (
    <Card padding={4} elevation="low">
      <VStack gap={1.5}>
        <HStack hAlign="between" vAlign="center" gap={2}>
          <Text type="label" size="xsm" color="secondary" weight="semibold">
            {label}
          </Text>
          {badgeLabel ? <Badge label={badgeLabel} variant={badgeVariant} /> : null}
        </HStack>
        <Heading level={3} weight="bold">
          <Text type="inherit" hasTabularNumbers>
            {value}
          </Text>
        </Heading>
        {sublabel ? (
          <Text type="supporting" size="xsm" color="secondary">
            {sublabel}
          </Text>
        ) : null}
      </VStack>
    </Card>
  );
}
