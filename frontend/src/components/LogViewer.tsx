import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useVirtualizer } from '@tanstack/react-virtual'
import { BarsArrowDownIcon } from '@heroicons/react/24/outline'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Badge, type BadgeProps } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { MultiSelect, type MultiSelectOption } from '@/components/ui/multi-select'
import { cn } from '@/lib/utils'
import { LOG_LEVEL_TOKEN, getTaskColorByTaskId, type StatusToken } from '@/lib/status'

// StatusToken uses semantic 'danger'; the Badge variant is shadcn's 'destructive'.
const TOKEN_TO_VARIANT: Record<StatusToken, BadgeProps['variant']> = {
  muted: 'muted',
  success: 'success',
  danger: 'destructive',
  warning: 'warning',
  info: 'info',
}
import { getLogs } from '@/repository'
import { socket } from '@/socket'
import type { LogEntry, LogLevel, Pipeline, PipelineRun } from '@/types'
import { formatNumber, formatTime } from '@/utils'
import TracebackInfoDialog from './TracebackInfoDialog'

interface Props {
  pipeline: Pipeline
  run: PipelineRun
}

/** Re-engage auto-scroll when the user is within this many px of the bottom. */
const SCROLL_LOCK_THRESHOLD = 30

const LEVEL_BORDER: Record<LogLevel, string> = {
  DEBUG: 'border-transparent',
  INFO: 'border-info',
  WARNING: 'border-warning',
  ERROR: 'border-danger',
}

const LogViewer: React.FC<Props> = ({ pipeline, run }) => {
  const [filter, setFilter] = useState<{ levels: string[]; tasks: string[]; search: string }>({
    levels: [],
    tasks: [],
    search: '',
  })
  const [scrollToBottom, setScrollToBottom] = useState(true)
  const queryClient = useQueryClient()
  const query = useQuery(getLogs(run.id))
  const scrollRef = useRef<HTMLDivElement>(null)

  // WS dedup + append — preserved verbatim from the original (the logs.jsonl file is authoritative;
  // a line can arrive via WS after its file fetch).
  const onWsMessage = useCallback(
    (message: string) => {
      queryClient.setQueryData<LogEntry[]>(['logs', run.id], (oldLogs = []) => {
        let log: LogEntry
        try {
          log = JSON.parse(message)
        } catch {
          return oldLogs
        }
        log.timestamp = new Date(log.timestamp)
        const key = `${log.timestamp.getTime()}|${log.level}|${log.task}|${log.message}`
        if (
          oldLogs.some(
            (l) => `${l.timestamp.getTime()}|${l.level}|${l.task}|${l.message}` === key
          )
        ) {
          return oldLogs
        }
        log.id = oldLogs.length
        return [...oldLogs, log]
      })
    },
    [run.id, queryClient]
  )

  useEffect(() => {
    socket.on(`logs.${run.id}`, onWsMessage)
    return () => {
      socket.off(`logs.${run.id}`, onWsMessage)
    }
  }, [run.id, onWsMessage])

  const onFilterChange = useCallback(
    (patch: Partial<{ levels: string[]; tasks: string[]; search: string }>) =>
      setFilter((f) => ({ ...f, ...patch })),
    []
  )

  // Scroll-lock detection on the scroll container itself (replaces the old wheel hack).
  const onScroll = useCallback(() => {
    const el = scrollRef.current
    if (!el) return
    const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight < SCROLL_LOCK_THRESHOLD
    setScrollToBottom(atBottom)
  }, [])

  if (query.isPending) return <div className="p-6 text-sm text-muted-foreground">加载中…</div>
  if (query.isError) return <div className="p-6 text-sm text-danger">加载日志出错</div>

  const search = filter.search.trim().toLowerCase()
  const logs = query.data.filter(
    (log) =>
      (filter.levels.length === 0 || filter.levels.includes(log.level)) &&
      (filter.tasks.length === 0 || filter.tasks.includes(log.task)) &&
      (!search || log.message.toLowerCase().includes(search))
  )

  const taskColors = getTaskColorByTaskId(pipeline.tasks)
  const taskNameById = useMemo(
    () => Object.fromEntries(pipeline.tasks.map((t) => [t.id, t.name])),
    [pipeline.tasks]
  )
  const hasLiveLogs = run.status === 'running' || run.status === 'pending'

  const taskOptions: MultiSelectOption[] = pipeline.tasks.map((t) => ({
    value: t.id,
    label: t.name,
    toneClass: taskColors[t.id]?.dot,
  }))
  const levelOptions: MultiSelectOption[] = (Object.keys(LEVEL_BORDER) as LogLevel[]).map((lv) => ({
    value: lv,
    label: lv,
  }))

  const rowVirtualizer = useVirtualizer({
    count: logs.length,
    getScrollElement: () => scrollRef.current,
    estimateSize: () => 32,
    overscan: 16,
    // Stable key so measured row heights are cached correctly across filtering.
    getItemKey: (index) => logs[index]?.id ?? index,
  })

  // Keep the view pinned to the latest line while streaming (unless the user scrolled up).
  useEffect(() => {
    if (!scrollToBottom) return
    const el = scrollRef.current
    el?.scrollTo({ top: el.scrollHeight })
  }, [logs.length, scrollToBottom])

  return (
    <div className="flex flex-col">
      {/* Toolbar */}
      <div className="flex flex-wrap items-center gap-2 border-b border-border bg-muted/30 p-3">
        <Input
          placeholder="🔍 搜索消息…"
          value={filter.search}
          onChange={(e) => onFilterChange({ search: e.target.value })}
          className="h-9 max-w-xs"
        />
        <div className="min-w-[12rem]">
          <MultiSelect
            options={taskOptions}
            value={filter.tasks}
            onValueChange={(tasks) => onFilterChange({ tasks })}
            placeholder="任务"
          />
        </div>
        <div className="min-w-[10rem]">
          <MultiSelect
            options={levelOptions}
            value={filter.levels}
            onValueChange={(levels) => onFilterChange({ levels })}
            placeholder="级别"
          />
        </div>
        <Button
          variant={scrollToBottom ? 'default' : 'outline'}
          size="icon"
          title="自动滚动到最新日志，点击切换"
          onClick={() => setScrollToBottom((s) => !s)}
        >
          <BarsArrowDownIcon className="h-4 w-4" />
        </Button>
        {hasLiveLogs && (
          <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
            <span className="relative flex h-2.5 w-2.5">
              <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-info opacity-75" />
              <span className="relative inline-flex h-2.5 w-2.5 rounded-full bg-info" />
            </span>
            实时
          </span>
        )}
        <span className="ml-auto text-xs tabular-nums text-muted-foreground">
          显示 {logs.length} / 共 {query.data.length}
        </span>
        {(filter.levels.length > 0 || filter.tasks.length > 0 || search) && (
          <Button variant="ghost" size="sm" onClick={() => setFilter({ levels: [], tasks: [], search: '' })}>
            清空过滤
          </Button>
        )}
      </div>

      {/* Virtualized body */}
      <div
        ref={scrollRef}
        onScroll={onScroll}
        className="relative max-h-[600px] overflow-auto font-mono text-xs"
      >
        {logs.length === 0 ? (
          <div className="p-8 text-center text-muted-foreground">暂无日志</div>
        ) : (
          <div style={{ height: `${rowVirtualizer.getTotalSize()}px`, position: 'relative' }}>
            {rowVirtualizer.getVirtualItems().map((vi) => {
              const log = logs[vi.index]
              const duration =
                vi.index !== 0 ? log.timestamp.getTime() - logs[vi.index - 1].timestamp.getTime() : -1
              return (
                <div
                  key={log.id}
                  data-index={vi.index}
                  ref={rowVirtualizer.measureElement}
                  className={cn(
                    'absolute left-0 top-0 flex min-h-[32px] w-full items-start gap-3 border-l-2 px-3 py-1.5 hover:bg-muted/50',
                    LEVEL_BORDER[log.level],
                    log.level === 'ERROR' && 'bg-danger/5',
                    log.level === 'WARNING' && 'bg-warning/5'
                  )}
                  style={{ transform: `translateY(${vi.start}px)` }}
                >
                  <span className="shrink-0 text-muted-foreground">
                    <time title={formatTime(log.timestamp, true)}>{formatTime(log.timestamp)}</time>
                    {duration >= 0 && <span className="ml-2 opacity-50">+{formatNumber(duration)}ms</span>}
                  </span>
                  <Badge variant={TOKEN_TO_VARIANT[LOG_LEVEL_TOKEN[log.level]]} className="shrink-0">
                    {log.level}
                  </Badge>
                  <span className="flex shrink-0 items-center gap-1.5">
                    <span className={cn('h-2 w-2 rounded-full', taskColors[log.task]?.dot)} />
                    {taskNameById[log.task] ?? log.task}
                  </span>
                  <span className="min-w-0 flex-1 whitespace-pre-wrap break-words">
                    {log.message}
                  </span>
                  {log.exc_info && <TracebackInfoDialog logEntry={log} />}
                </div>
              )
            })}
          </div>
        )}
      </div>
    </div>
  )
}

export default LogViewer
