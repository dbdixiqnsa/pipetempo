import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowPathIcon, PlusIcon, XMarkIcon } from '@heroicons/react/24/outline'
import { useEffect, useRef, useState } from 'react'

import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import DateField from '@/components/ui/date-field'
import TimeField from '@/components/ui/time-field'
import { Input } from '@/components/ui/input'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { TimeInputWithWheels } from '@/components/ui/time-wheel-picker'
import {
  createSchedule,
  deleteSchedule,
  listSchedules,
  updateSchedule,
} from '@/repository'
import { Pipeline } from '@/types'
import { formatDateTime } from '@/utils'
import { getServerNowMs } from '@/utils/serverTime'
import {
  formatCountdown,
  formatTimeInput,
  formatTimeList,
  generateIntervalTimes,
  isoToLocalInput,
  localInputToIso,
  mergeDateInput,
  sortTimeList,
  splitDateInput,
} from '@/utils/datetime'

// Encapsulated: the pipeline-level "运行计划" is stored as a single schedule
// under a fixed trigger id. The user never sees "trigger" / "date" / "cron" /
// "daily" / APScheduler terminology -- just a datetime picker (run once) or a
// list of daily times. The "每 N 时" shortcut only generates times into that
// list; it does not introduce a new trigger type.
const START_TRIGGER_ID = 'start'

/** Local "YYYY-MM-DD" for today. Used to default the once-mode date when the
 * user sets a time before picking a date (otherwise the time would not stick,
 * since a datetime needs a date). */
function todayLocalDate(): string {
  const d = new Date()
  const p = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`
}

interface Props {
  pipeline: Pipeline
}

/**
 * A single daily time point shown as a chip. Clicking the label opens a
 * non-looping wheel picker (Popover) that edits the value live; the ✕ removes
 * it. Live (no draft): every wheel tick calls onChange immediately.
 */
const TimeChip: React.FC<{
  value: string
  disabled?: boolean
  onChange: (v: string) => void
  onDelete: () => void
}> = ({ value, disabled, onChange, onDelete }) => {
  const [open, setOpen] = useState(false)
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <span className="inline-flex items-stretch overflow-hidden rounded-md border border-input bg-card shadow-soft">
        <PopoverTrigger asChild>
          <button
            type="button"
            disabled={disabled}
            className="inline-flex h-8 items-center px-2.5 text-sm tabular-nums text-foreground transition-colors hover:bg-accent hover:text-accent-foreground disabled:pointer-events-none disabled:opacity-50"
          >
            {value}
          </button>
        </PopoverTrigger>
        <button
          type="button"
          disabled={disabled}
          onClick={onDelete}
          aria-label="删除该时间点"
          className="inline-flex items-center border-l border-input px-1.5 text-muted-foreground transition-colors hover:bg-danger hover:text-danger-foreground disabled:pointer-events-none disabled:opacity-50"
        >
          <XMarkIcon className="h-3.5 w-3.5" />
        </button>
      </span>
      <PopoverContent className="w-auto p-3" align="start">
        <TimeInputWithWheels value={value} onChange={onChange} disabled={disabled} />
      </PopoverContent>
    </Popover>
  )
}

/**
 * "+ 添加" opens a wheel picker (local draft) and appends the chosen time on
 * confirm. Equal times are ignored (dedup).
 */
const AddTimeButton: React.FC<{
  disabled?: boolean
  onAdd: (v: string) => void
}> = ({ disabled, onAdd }) => {
  const [open, setOpen] = useState(false)
  const [draft, setDraft] = useState('12:00')
  return (
    <Popover
      open={open}
      onOpenChange={(o) => {
        setOpen(o)
        if (o) setDraft('12:00')
      }}
    >
      <PopoverTrigger asChild>
        <Button variant="outline" size="sm" disabled={disabled} className="h-8">
          <PlusIcon className="h-3.5 w-3.5" />
          添加
        </Button>
      </PopoverTrigger>
      <PopoverContent className="w-auto p-3" align="start">
        <TimeInputWithWheels value={draft} onChange={setDraft} disabled={disabled} />
        <Button
          size="sm"
          className="mt-2 w-full"
          disabled={disabled}
          onClick={() => {
            onAdd(draft)
            setOpen(false)
          }}
        >
          添加该时间
        </Button>
      </PopoverContent>
    </Popover>
  )
}

const PipelineStartPlan: React.FC<Props> = ({ pipeline }) => {
  const qc = useQueryClient()
  const schedulesQuery = useQuery(listSchedules(pipeline.id))
  const startSchedule = (schedulesQuery.data ?? []).find(
    (s) => s.trigger_id === START_TRIGGER_ID
  )

  // 'once' mode uses `value` (a datetime-local string);
  // 'daily' mode uses `times` (a list of "HH:MM" strings).
  const [value, setValue] = useState('')
  const [times, setTimes] = useState<string[]>([])
  const [mode, setMode] = useState<'once' | 'daily'>('once')
  const [customN, setCustomN] = useState(2)

  // Re-seed only when the persisted schedule identity actually changes, so a
  // refetch (e.g. after 保存) does NOT clobber in-progress edits in the list.
  const lastSeed = useRef<string | undefined>(undefined)
  useEffect(() => {
    const key = startSchedule
      ? `${startSchedule.trigger_type}:${JSON.stringify(startSchedule.config)}`
      : undefined
    if (key === lastSeed.current) return
    lastSeed.current = key

    const tt = startSchedule?.trigger_type
    // Mode follows the persisted schedule's type ONLY when a schedule exists,
    // so clearing (schedule gone) keeps the user in their current mode to
    // re-enter values; a fresh load with no schedule defaults to 'once'.
    if (startSchedule) {
      setMode(tt === 'cron' || tt === 'daily' ? 'daily' : 'once')
    }
    // run-once value (meaningful only in 'once' mode)
    const runDate = startSchedule?.config?.run_date
    setValue(runDate ? isoToLocalInput(runDate) : '')
    // daily times: 'daily' -> config.times; legacy 'cron' -> 1-element list
    if (tt === 'daily') {
      const rawTimes = startSchedule?.config?.times
      setTimes(sortTimeList(Array.isArray(rawTimes) ? (rawTimes as string[]) : []))
    } else if (tt === 'cron') {
      const one = formatTimeInput(startSchedule?.config ?? {})
      setTimes(one ? [one] : [])
    } else {
      setTimes([])
    }
  }, [startSchedule])

  const invalidate = async () => {
    await qc.invalidateQueries({ queryKey: ['schedules', pipeline.id] })
    await qc.invalidateQueries({ queryKey: ['pipeline', pipeline.id] })
  }

  const createMut = useMutation({ ...createSchedule(pipeline.id), onSuccess: invalidate })
  const updateMut = useMutation({
    ...updateSchedule(pipeline.id, START_TRIGGER_ID),
    onSuccess: invalidate,
  })
  const deleteMut = useMutation({
    ...deleteSchedule(pipeline.id, START_TRIGGER_ID),
    onSuccess: invalidate,
  })

  const saving = createMut.isPending || updateMut.isPending
  const errorMsg = (createMut.error || updateMut.error || deleteMut.error)?.message

  const cleanedDaily = sortTimeList(times)
  const canSave = mode === 'daily' ? cleanedDaily.length > 0 : !!value

  const save = () => {
    if (mode === 'daily') {
      const cleaned = sortTimeList(times)
      if (cleaned.length === 0) return
      const config = { times: cleaned }
      if (startSchedule) {
        updateMut.mutate({ trigger_type: 'daily', config })
      } else {
        createMut.mutate({ trigger_id: START_TRIGGER_ID, trigger_type: 'daily', config })
      }
    } else {
      if (!value) return
      const config = { run_date: localInputToIso(value) }
      if (startSchedule) {
        updateMut.mutate({ trigger_type: 'date', config })
      } else {
        createMut.mutate({ trigger_id: START_TRIGGER_ID, trigger_type: 'date', config })
      }
    }
  }

  const clear = () => {
    setValue('')
    setTimes([])
    if (startSchedule) deleteMut.mutate()
  }

  // Pause/resume the daily plan without touching the time points: PATCHes only
  // `paused`, so the server merges config (the times list) unchanged.
  const paused = !!startSchedule?.paused
  const togglePause = () => updateMut.mutate({ paused: !paused })

  // Daily-mode list operations. Times stay in the wheel's normalized "HH:MM"
  // form (so no parse step); dedup + chronological sort happen at save time
  // (sortTimeList). Edits update in place to keep chips from jumping while a
  // wheel popover is open.
  const applyInterval = (n: number) => setTimes(generateIntervalTimes(n))
  const updateTime = (i: number, v: string) =>
    setTimes((prev) => {
      const next = [...prev]
      next[i] = v
      return next
    })
  const removeTime = (i: number) =>
    setTimes((prev) => prev.filter((_, idx) => idx !== i))
  const addTime = (v: string) =>
    setTimes((prev) => (prev.includes(v) ? prev : [...prev, v]))

  const nextRun = pipeline.getNextFireTime()

  // Live countdown to nextRun, ticking once per second. Use the server clock
  // (corrected for browser/server skew) so the countdown tracks the server's
  // notion of when nextRun arrives, not the browser's.
  const [now, setNow] = useState(() => getServerNowMs())
  useEffect(() => {
    if (!nextRun) return
    const id = window.setInterval(() => setNow(getServerNowMs()), 1000)
    return () => window.clearInterval(id)
  }, [nextRun])

  const remainingMs = nextRun ? nextRun.getTime() - now : -1
  const counting = remainingMs > 0

  // The moment the start time arrives, refresh once so nextRun clears (the
  // one-shot date trigger is consumed) and the "expired" message shows.
  const invalidatedFor = useRef<Date | null>(null)
  useEffect(() => {
    if (nextRun && remainingMs <= 0 && invalidatedFor.current !== nextRun) {
      invalidatedFor.current = nextRun
      qc.invalidateQueries({ queryKey: ['pipeline', pipeline.id] })
      qc.invalidateQueries({ queryKey: ['schedules', pipeline.id] })
    }
  }, [nextRun, remainingMs, qc, pipeline.id])

  // 'once' mode splits the datetime into a date input + a non-looping time
  // wheel; both read/write the same `value` ("YYYY-MM-DDTHH:MM") via helpers.
  const { date: datePart, time: timePart } = splitDateInput(value)

  return (
    <Card className="p-6">
      <h3 className="text-base font-semibold leading-none tracking-tight">运行计划</h3>
      <p className="mt-1 text-sm text-muted-foreground">
        {pipeline.pipeline_type === 'service'
          ? '到点时启动空闲服务。手动停止后，已启用的计划仍会在下个计划时间启动服务。'
          : '支持一次性或每天多个时刻。每个计划时刻独立启动一次脚本，同一脚本的多次运行可以同时执行。'}
      </p>

      <label className="mt-4 inline-flex w-fit cursor-pointer select-none items-center gap-2">
        <input
          type="checkbox"
          checked={mode === 'daily'}
          disabled={saving}
          onChange={(e) => {
            setMode(e.target.checked ? 'daily' : 'once')
            setValue('') // datetime vs time values are incompatible; clear on switch
            setTimes([])
          }}
          className="h-4 w-4 rounded border-input text-primary focus:ring-ring"
        />
        <span className="text-sm text-foreground">每天运行</span>
      </label>

      {mode === 'daily' ? (
        <div className="mt-3 flex flex-col gap-3">
          {/* 快捷：每 N 时 一键填充整点 */}
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="mr-1 text-xs text-muted-foreground">快捷</span>
            <span className="text-xs text-muted-foreground">每</span>
            <Input
              type="number"
              min={1}
              max={23}
              value={customN}
              disabled={saving}
              onChange={(e) => {
                const v = Math.max(1, Math.min(23, parseInt(e.target.value, 10) || 1))
                setCustomN(v)
              }}
              className="h-8 w-14 text-center"
            />
            <span className="text-xs text-muted-foreground">时</span>
            <Button
              variant="outline"
              size="sm"
              disabled={saving}
              className="h-8"
              onClick={() => applyInterval(customN)}
            >
              应用
            </Button>
          </div>

          {/* 时间点 chips（点击编辑 · ✕ 删除） */}
          <div>
            <span className="text-xs text-muted-foreground">
              每天运行时间（点击编辑 · ✕ 删除）
            </span>
            <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
              {times.map((t, i) => (
                <TimeChip
                  key={i}
                  value={t}
                  disabled={saving}
                  onChange={(v) => updateTime(i, v)}
                  onDelete={() => removeTime(i)}
                />
              ))}
              <AddTimeButton disabled={saving} onAdd={addTime} />
            </div>
          </div>

          {cleanedDaily.length > 0 && (
            <span className="text-xs text-muted-foreground">
              每日运行：{formatTimeList(cleanedDaily)}（共 {cleanedDaily.length} 次/天）
            </span>
          )}
        </div>
      ) : (
        <div className="mt-3 flex flex-wrap items-start gap-4">
          <div className="flex flex-col gap-1">
            <span className="text-xs text-muted-foreground">开始日期</span>
            <DateField
              value={datePart}
              disabled={saving}
              onChange={(d) => setValue(mergeDateInput(d, timePart))}
            />
          </div>
          <div className="flex flex-col gap-1">
            <span className="text-xs text-muted-foreground">开始时间</span>
            <TimeField
              value={datePart ? timePart : ''}
              disabled={saving}
              onChange={(t) => setValue(mergeDateInput(datePart || todayLocalDate(), t))}
            />
          </div>
        </div>
      )}

      <div className="mt-3 flex flex-wrap items-end justify-start gap-3">
        <Button onClick={save} disabled={saving || !canSave}>
          {saving && <ArrowPathIcon className="mr-2 h-4 w-4 animate-spin" />}
          保存
        </Button>
        {startSchedule && mode === 'daily' && (
          <Button
            variant={paused ? 'default' : 'outline'}
            onClick={togglePause}
            disabled={saving}
          >
            {paused ? '恢复运行' : '暂停'}
          </Button>
        )}
        {startSchedule && (
          <Button
            variant="destructive"
            onClick={clear}
            disabled={deleteMut.isPending}
          >
            清除
          </Button>
        )}
      </div>

      {mode === 'daily' && (
        <span className="mt-2 block text-xs text-muted-foreground">
          按服务器时区执行（镜像默认 Asia/Shanghai；部署时若修改 TZ 环境变量则以实际为准）
        </span>
      )}

      {mode === 'daily' && paused && (
        <span className="mt-2 block text-xs text-warning">
          已暂停：计划不会自动运行（时间点已保留，可点「恢复运行」继续）
        </span>
      )}

      {nextRun && counting && !paused && (
        <div className="mt-3">
          <span className="text-sm text-foreground">
            下次运行：<span className="font-semibold">{formatDateTime(nextRun)}</span>
          </span>
          <span className="mt-1 block text-sm text-foreground">
            距开始还有：
            <span className="ml-1 font-mono text-base font-semibold text-primary">
              {formatCountdown(remainingMs)}
            </span>
          </span>
        </div>
      )}
      {nextRun && !counting && mode === 'once' && (
        <span className="mt-3 block text-sm text-success">
          已到开始时间，即将启动运行…
        </span>
      )}
      {!nextRun && startSchedule && mode === 'once' && (
        <span className="mt-3 block italic text-sm text-muted-foreground">
          该开始时间已到期或已运行（可重新设置）。
        </span>
      )}

      {errorMsg && (
        <span className="mt-2 block text-sm text-danger">
          {errorMsg}
        </span>
      )}
    </Card>
  )
}

export default PipelineStartPlan
