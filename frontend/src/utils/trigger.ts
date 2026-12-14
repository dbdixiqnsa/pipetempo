import { MANUAL_TRIGGER } from '@/constants'
import type { Pipeline, PipelineSchedule } from '@/types'

const pad = (n: number) => String(n).padStart(2, '0')

/** Human-readable Chinese description of a schedule's firing condition. */
export function describeSchedule(s: PipelineSchedule): string {
  const base = describeActive(s)
  return s.paused ? `${base}（已暂停）` : base
}

function describeActive(s: PipelineSchedule): string {
  switch (s.trigger_type) {
    case 'daily': {
      const times = Array.isArray(s.config?.times)
        ? (s.config.times as string[]).filter((t) => typeof t === 'string' && t)
        : []
      if (times.length === 0) return '每天定时'
      // No time points in the label — just the daily frequency.
      return `每天 ${times.length} 次`
    }
    case 'date': {
      const iso = s.config?.run_date
      if (typeof iso !== 'string' || !iso) return '一次性'
      const d = new Date(iso)
      if (Number.isNaN(d.getTime())) return '一次性'
      return `一次性 · ${d.getFullYear()}年${d.getMonth() + 1}月${d.getDate()}日 ${pad(
        d.getHours()
      )}:${pad(d.getMinutes())}`
    }
    case 'interval': {
      const c = s.config ?? {}
      const parts: string[] = []
      if (c.days) parts.push(`${c.days} 天`)
      if (c.hours) parts.push(`${c.hours} 小时`)
      if (c.minutes) parts.push(`${c.minutes} 分钟`)
      if (c.seconds) parts.push(`${c.seconds} 秒`)
      return parts.length ? `每 ${parts.join(' ')}` : '定时（间隔）'
    }
    case 'cron':
      return '定时（Cron）'
    default:
      return s.trigger_type || '定时'
  }
}

/**
 * Chinese display name for a trigger, given its id and the pipeline/schedules
 * context. Used wherever a trigger is labeled in the UI:
 *   `_manual`        -> 手动运行
 *   UI schedule      -> describeSchedule (e.g. 每天 09:00、12:00 / 每 2 小时)
 *   code-defined     -> its declared name (pipeline.triggers[].name)
 *   unknown          -> the raw id (fallback)
 */
export function getTriggerDisplayName(
  triggerId: string,
  pipeline?: Pipeline | null,
  schedules?: PipelineSchedule[],
  pipelineId?: string
): string {
  if (triggerId === MANUAL_TRIGGER.id) return '手动运行'
  // Scope schedules to the pipeline when known: trigger_id is only unique
  // within a pipeline, so a merged list (e.g. the global runs view) must be
  // filtered to avoid matching another pipeline's same-id schedule.
  const scoped = pipelineId
    ? (schedules ?? []).filter((s) => s.pipeline_id === pipelineId)
    : schedules ?? []
  const sched = scoped.find((s) => s.trigger_id === triggerId)
  if (sched) return describeSchedule(sched)
  const trig = pipeline?.triggers.find((t) => t.id === triggerId)
  return trig?.name ?? triggerId
}
