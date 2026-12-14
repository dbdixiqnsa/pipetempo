import { Badge, type BadgeProps } from './badge'
import { STATUS_LABEL, STATUS_TOKEN, type StatusToken } from '@/lib/status'
import { STATUS_ICONS } from '@/utils'
import type { PipelineRunStatus } from '@/types'

// StatusToken uses semantic 'danger'; the Badge variant is shadcn's 'destructive'.
const TOKEN_TO_VARIANT: Record<StatusToken, BadgeProps['variant']> = {
  muted: 'muted',
  success: 'success',
  danger: 'destructive',
  warning: 'warning',
  info: 'info',
}

export const StatusBadge: React.FC<{ status: PipelineRunStatus; icon?: boolean; className?: string }> = ({
  status,
  icon = true,
  className,
}) => {
  const Icon = STATUS_ICONS[status]
  return (
    <Badge variant={TOKEN_TO_VARIANT[STATUS_TOKEN[status]]} className={className}>
      {icon && Icon && <Icon className="h-3.5 w-3.5" />}
      {STATUS_LABEL[status]}
    </Badge>
  )
}
