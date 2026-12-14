import type { PipelineRunStatus, LogLevel, Task } from '@/types'

// Semantic status → Badge variant + dot classes (static literals, purge-safe).
export type StatusToken = 'muted' | 'success' | 'danger' | 'warning' | 'info'

export const STATUS_TOKEN: Record<PipelineRunStatus, StatusToken> = {
  queued: 'warning',
  pending: 'muted',
  completed: 'success',
  failed: 'danger',
  cancelled: 'muted',
  running: 'info',
  skipped: 'warning',
}

export const STATUS_LABEL: Record<PipelineRunStatus, string> = {
  queued: '排队中',
  pending: '待执行',
  completed: '已完成',
  failed: '失败',
  cancelled: '已取消',
  running: '运行中',
  skipped: '已跳过',
}

// Log level → badge variant + left-border/dot color classes.
export const LOG_LEVEL_TOKEN: Record<LogLevel, StatusToken> = {
  DEBUG: 'muted',
  INFO: 'info',
  WARNING: 'warning',
  ERROR: 'danger',
}

// Static task color palette — full literal class strings (fixes the dynamic `bg-${c}-500` purge risk).
const TASK_PALETTE: { dot: string; bar: string }[] = [
  { dot: 'bg-cyan-500', bar: 'bg-cyan-500' },
  { dot: 'bg-violet-500', bar: 'bg-violet-500' },
  { dot: 'bg-pink-500', bar: 'bg-pink-500' },
  { dot: 'bg-emerald-500', bar: 'bg-emerald-500' },
  { dot: 'bg-orange-500', bar: 'bg-orange-500' },
  { dot: 'bg-fuchsia-500', bar: 'bg-fuchsia-500' },
  { dot: 'bg-sky-500', bar: 'bg-sky-500' },
]

export const getTaskColor = (task: Task, index: number) => TASK_PALETTE[index % TASK_PALETTE.length]
export const getTaskColorByTaskId = (tasks: Task[]) =>
  Object.fromEntries(tasks.map((t, i) => [t.id, TASK_PALETTE[i % TASK_PALETTE.length]])) as Record<string, { dot: string; bar: string }>
