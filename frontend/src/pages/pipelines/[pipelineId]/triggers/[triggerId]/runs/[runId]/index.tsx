import { StopCircleIcon } from '@heroicons/react/24/outline'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { addMilliseconds, isSameDay } from 'date-fns'
import { useParams } from 'react-router'
import { useEffect, useState } from 'react'

import Dialog from '@/components/Dialog'
import LogViewer from '@/components/LogViewer'
import StatusBadge from '@/components/StatusBadge'
import RunsTasksList from '@/components/Tasks'
import Timer from '@/components/Timer'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { ProportionBar } from '@/components/ui/proportion-bar'
import { getPipeline, getRun, stopRun } from '@/repository'
import { socket } from '@/socket'
import { formatDateTime, formatRunTimestamp } from '@/utils'
import { formatDuration } from '@/utils/duration'
import { getTaskColor } from '@/lib/status'
import { cn } from '@/lib/utils'

const RunViewPage = () => {
  const queryClient = useQueryClient()
  const urlParams = useParams()
  const pipelineId = urlParams.pipelineId as string
  const triggerId = urlParams.triggerId as string
  const runId = parseInt(urlParams.runId as string)

  const [confirmStop, setConfirmStop] = useState(false)
  const stopMutation = useMutation(stopRun(runId))

  useEffect(() => {
    const onRunUpdate = () => {
      queryClient.invalidateQueries({
        queryKey: getRun(pipelineId, triggerId, runId).queryKey,
      })
      // Re-sync the log table with the authoritative logs.jsonl file. Live
      // logs stream over WebSocket; if any were dropped (lag, reconnect, or
      // the stop-kill window), this refetch fills them in on each status
      // change so the table always converges to the complete file.
      queryClient.invalidateQueries({ queryKey: ['logs', runId] })
    }
    socket.on('run-update', onRunUpdate)

    return () => {
      socket.off('run-update', onRunUpdate)
    }
  }, [pipelineId, triggerId, runId, queryClient])

  const pipelineQuery = useQuery(getPipeline(pipelineId))
  const runQuery = useQuery(getRun(pipelineId, triggerId, runId))

  if (pipelineQuery.isPending) {
    return <div className="p-6 text-sm text-muted-foreground">加载中…</div>
  }

  if (pipelineQuery.isError) {
    return <div className="p-6 text-sm text-danger">错误</div>
  }

  const pipeline = pipelineQuery.data
  const run = runQuery.data

  if (!run) {
    return <div className="p-6 text-sm text-muted-foreground">未找到运行记录</div>
  }

  const isQueued = run.status === 'queued'
  const isExecuting = run.status === 'running' || run.status === 'pending'

  const totalTasksDuration = (run.tasks_run || []).reduce(
    (tot, cur) => tot + cur.duration,
    0
  )
  const tasksRunDurations = (run.tasks_run || []).map((tr) =>
    totalTasksDuration ? (tr.duration / totalTasksDuration) * 100 : 0
  )

  const runEndTime = addMilliseconds(run.start_time, run.duration)

  return (
    <div className="space-y-6">
      <div>
        <div className="flex flex-col gap-2 md:flex-row md:items-center md:justify-between">
          <h1 className="truncate text-xl font-semibold tracking-tight">运行 #{runId}</h1>
          {isExecuting && (
            <Button
              variant="destructive"
              size="sm"
              onClick={() => setConfirmStop(true)}
            >
              <StopCircleIcon className="h-4 w-4" />
              停止
            </Button>
          )}
        </div>
      </div>

      <div className="grid grid-cols-1 gap-6 md:grid-cols-3">
        <RunsTasksList pipeline={pipeline} run={run} />

        <Card className="p-5">
          <div className="flex items-start justify-between">
            <span className="text-sm text-muted-foreground">耗时</span>
            <StatusBadge status={run.status} />
          </div>

          <div className="mt-2 flex items-baseline gap-3 truncate">
            <span className="text-3xl font-semibold tabular-nums">
              {isQueued ? '—' : !isExecuting ? (
                formatDuration(run.duration)
              ) : (
                <Timer elapsedMs={run.duration} />
              )}
            </span>
          </div>

          <ProportionBar
            values={tasksRunDurations.map((p, i) => ({
              value: p,
              toneClass: getTaskColor(pipeline.tasks[i], i).bar,
            }))}
            className="mt-3"
          />

          <div className="mt-2 flex items-start justify-between">
            <div>
              <p className="text-xs text-muted-foreground">开始</p>
              <span
                className="text-sm font-semibold tabular-nums"
                title={formatDateTime(run.start_time, true)}
              >
                {isQueued ? '等待启动' : formatRunTimestamp(run.start_time, true)}
              </span>
            </div>

            <div className="text-right">
              <p className="text-xs text-muted-foreground">结束</p>
              <span
                className="text-sm font-semibold tabular-nums"
                title={isExecuting || isQueued ? undefined : formatDateTime(runEndTime, true)}
              >
                {isExecuting || isQueued ? '—' : formatRunTimestamp(runEndTime, !isSameDay(run.start_time, runEndTime))}
              </span>
            </div>
          </div>
          {run.scheduled_for && (
            <p className="mt-2 text-xs text-muted-foreground">计划时间 {formatDateTime(run.scheduled_for)}</p>
          )}
        </Card>
      </div>

      <Card className="p-0 overflow-hidden">
        <LogViewer pipeline={pipeline} run={run} />
      </Card>

      <Dialog
        isOpen={confirmStop}
        title="停止运行"
        onClose={() => setConfirmStop(false)}
        footer={
          <>
            <Button
              variant="outline"
              onClick={() => setConfirmStop(false)}
              disabled={stopMutation.isPending}
            >
              取消
            </Button>
            <Button
              variant="destructive"
              disabled={stopMutation.isPending}
              onClick={async () => {
                try {
                  await stopMutation.mutateAsync()
                  await queryClient.invalidateQueries({ queryKey: ['runs'] })
                  setConfirmStop(false)
                } catch {
                  // Leave the dialog open so the user sees the run wasn't stopped.
                  // The error is available on stopMutation.error if we want to surface it.
                }
              }}
            >
              <StopCircleIcon className={cn('h-4 w-4', stopMutation.isPending && 'animate-spin')} />
              确认停止
            </Button>
          </>
        }
      >
        <span className="text-sm text-foreground">
          确定要停止运行 #{runId} 吗？正在执行的任务将被立即终止。
        </span>
        {stopMutation.error && <p role="alert" className="mt-2 text-sm text-danger">{stopMutation.error.message}</p>}
      </Dialog>
    </div>
  )
}

export default RunViewPage
