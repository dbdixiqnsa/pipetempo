import { Link } from 'react-router'
import { Card } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { MetricChip } from '@/components/ui/metric-chip'
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger, DropdownMenuSeparator } from '@/components/ui/dropdown-menu'
import { EllipsisHorizontalIcon, PencilIcon, PlayIcon, TrashIcon, ClipboardDocumentIcon, ClockIcon } from '@heroicons/react/24/outline'
import { formatDistanceToNow, format } from 'date-fns'
import { zhCN } from 'date-fns/locale'
import type { Pipeline, PipelineRun } from '@/types'
import { getTaskColor } from '@/lib/status'
import { StatusBadge } from '@/components/ui/status-badge'
import { cn } from '@/lib/utils'
import ServiceControls from './ServiceControls'
import Timer from './Timer'
import { formatDuration } from '@/utils/duration'

export interface PipelineAggregates {
  total: number
  completed: number
  failed: number
  running: number
  lastRun?: PipelineRun
}

interface Props {
  pipeline: Pipeline
  aggregates?: PipelineAggregates
  onManualRun: (pipeline: Pipeline) => void
  onEdit: (pipeline: Pipeline) => void
  onDelete: (pipeline: Pipeline) => void
}

const PipelineCard: React.FC<Props> = ({ pipeline, aggregates, onManualRun, onEdit, onDelete }) => {
  const nextFire = pipeline.getNextFireTime()
  const stageCount = pipeline.tasks.length
  const firstColor = pipeline.tasks.length ? getTaskColor(pipeline.tasks[0], 0).dot : 'bg-primary'

  // 正在运行：有处于 running 状态的运行记录
  const isService = pipeline.pipeline_type === 'service'
  const isRunning = isService ? !!pipeline.active_run : !!aggregates && aggregates.running > 0

  // 每日定时待运行：存在未过期、UI 配置的每日调度（OrTrigger of per-time CronTriggers，
  // 其序列化形式为 "or[cron[hour='9', minute='0'], ...]"）
  const isDailyScheduled = !isRunning && pipeline.triggers.some(
    (t) =>
      t.is_ui_schedule &&
      !!t.next_fire_time &&
      t.next_fire_time.getTime() > Date.now() &&
      typeof t.schedule === 'string' &&
      /^or\[cron\[hour=/.test(t.schedule)
  )

  // 运行态优先于待运行态；前者高亮 + 脉冲，后者用琥珀色描边提示已排程。
  const accentBar = isRunning
    ? 'bg-info animate-pulse'
    : isDailyScheduled
      ? 'bg-warning'
      : firstColor

  return (
    <Card
      className={cn(
        'group relative overflow-hidden p-5 transition-shadow hover:shadow-hover',
        isRunning && 'ring-2 ring-info/50 bg-info/5',
        isDailyScheduled && 'ring-1 ring-warning/40 bg-warning/5'
      )}
    >
      <span className={cn('absolute inset-y-0 left-0 w-1', accentBar)} />
      <div className="flex items-start justify-between gap-2 pl-2">
        <div className="min-w-0">
          <Link
            to={`/pipelines/${pipeline.id}`}
            className="after:absolute after:inset-0 text-base font-semibold tracking-tight hover:text-primary"
          >
            {pipeline.name}
          </Link>
          {pipeline.description && (
            <p className="mt-0.5 truncate text-sm text-muted-foreground">{pipeline.description}</p>
          )}
        </div>
        <div className="relative z-10 flex shrink-0 items-center gap-1">
          {isService ? <ServiceControls pipeline={pipeline} /> : <Button variant="outline" size="sm" onClick={() => onManualRun(pipeline)}>
            <PlayIcon className="h-4 w-4" />手动运行
          </Button>}
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button variant="ghost" size="icon" aria-label="更多"><EllipsisHorizontalIcon className="h-4 w-4" /></Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              <DropdownMenuItem onClick={() => onEdit(pipeline)}><PencilIcon className="h-4 w-4" />编辑信息</DropdownMenuItem>
              {!isService && <DropdownMenuItem onClick={() => onManualRun(pipeline)}><PlayIcon className="h-4 w-4" />手动运行</DropdownMenuItem>}
              <DropdownMenuItem onClick={() => navigator.clipboard?.writeText(pipeline.id)}><ClipboardDocumentIcon className="h-4 w-4" />复制 ID</DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuItem className="text-danger focus:text-danger" onClick={() => onDelete(pipeline)}><TrashIcon className="h-4 w-4" />删除</DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-1.5 pl-2">
        <MetricChip>{isService ? '服务型' : '脚本型'}</MetricChip>
        <MetricChip>{stageCount} 阶段</MetricChip>
        {pipeline.hasTrigger() && nextFire && (
          <MetricChip>{formatDistanceToNow(nextFire, { addSuffix: true, locale: zhCN })}</MetricChip>
        )}
        {isDailyScheduled && nextFire && (
          <MetricChip icon={ClockIcon} tone="text-warning">
            下次 {format(nextFire, 'yyyy年M月d日 HH:mm', { locale: zhCN })}
          </MetricChip>
        )}
        {aggregates && (
          <>
            {aggregates.completed > 0 && <MetricChip tone="text-success">✓ {aggregates.completed}</MetricChip>}
            {aggregates.failed > 0 && <MetricChip tone="text-danger">✗ {aggregates.failed}</MetricChip>}
            {aggregates.running > 0 && <MetricChip tone="text-info">◐ {aggregates.running}</MetricChip>}
          </>
        )}
      </div>

      {aggregates?.lastRun && (
        <Link
          to={`/pipelines/${aggregates.lastRun.pipeline_id}/triggers/${aggregates.lastRun.trigger_id}/runs/${aggregates.lastRun.id}`}
          className="relative z-10 mt-3 flex items-center justify-between gap-2 rounded-md border border-border bg-muted/30 px-3 py-2 text-xs text-muted-foreground transition-colors hover:bg-muted pl-3"
        >
          <span className="flex min-w-0 items-center gap-2">
            <StatusBadge status={aggregates.lastRun.status} className="shrink-0" />
            <span className="truncate">{formatDistanceToNow(aggregates.lastRun.start_time, { addSuffix: true, locale: zhCN })}</span>
            <span className="shrink-0 tabular-nums">
              {aggregates.lastRun.status === 'running'
                ? <Timer elapsedMs={aggregates.lastRun.duration} />
                : formatDuration(aggregates.lastRun.duration)}
            </span>
          </span>
          <span className="shrink-0 font-medium">#{aggregates.lastRun.id}</span>
        </Link>
      )}
    </Card>
  )
}

export default PipelineCard
