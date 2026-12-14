import { UseQueryResult, useMutation, useQuery, useQueries, useQueryClient } from '@tanstack/react-query'
import { formatDistanceToNow, differenceInDays } from 'date-fns'
import { zhCN } from 'date-fns/locale'
import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { HTTPError } from 'ky'
import { CheckCircleIcon, TrashIcon } from '@heroicons/react/24/outline'

import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { StatusBadge } from '@/components/ui/status-badge'
import Dialog from '@/components/Dialog'
import { clearRuns, listPipelines, listSchedules } from '@/repository'
import { PipelineRun } from '@/types'
import { formatDateTime } from '@/utils'
import { getTriggerDisplayName } from '@/utils/trigger'
import Timer from './Timer'
import { formatDuration } from '@/utils/duration'
import ErrorAlert from './queries/Error'
import { TableLoader } from './queries/Loaders'

interface Props {
  pipelineId?: string
  query: UseQueryResult<PipelineRun[], HTTPError>
  triggerId?: string
}

const RunsList: React.FC<Props> = ({ pipelineId, query, triggerId }) => {
  const runs = query.data ?? []
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const [confirmClear, setConfirmClear] = useState(false)
  const clearMutation = useMutation(clearRuns())
  const isGlobal = !pipelineId && !triggerId
  // Resolve trigger ids to Chinese display names. A run may belong to any
  // pipeline (the dashboard / global view shows them all), so fetch every
  // pipeline and all their schedules (cached per pipeline by react-query) and
  // resolve per run.pipeline_id to keep same-id triggers from colliding.
  const pipelinesQ = useQuery(listPipelines())
  const allSchedulesQ = useQueries({
    queries: (pipelinesQ.data ?? []).map((p) => listSchedules(p.id)),
  })
  const pipelinesById = new Map((pipelinesQ.data ?? []).map((p) => [p.id, p]))
  const allSchedules = allSchedulesQ.flatMap((q) => q.data ?? [])
  const [toast, setToast] = useState<string | null>(null)

  useEffect(() => {
    if (!toast) return
    const timer = setTimeout(() => setToast(null), 3000)
    return () => clearTimeout(timer)
  }, [toast])

  const numberOfColumns = 4 + Number(!!pipelineId) + Number(!!triggerId)

  return (
    <Card className="p-0 overflow-hidden">
      <div className="flex items-center justify-between p-6 pb-2">
        <h2 className="text-base font-semibold">运行记录</h2>
        {isGlobal && (
          <Button
            variant="destructive"
            size="sm"
            onClick={() => setConfirmClear(true)}
          >
            <TrashIcon className="h-4 w-4 mr-2" />
            清空
          </Button>
        )}
      </div>

      <Table containerClassName="max-h-[50vh]">
        <TableHeader className="sticky top-0 bg-card z-10">
          <TableRow>
            <TableHead className="text-right">#</TableHead>
            <TableHead>状态</TableHead>
            {!pipelineId && <TableHead>流水线</TableHead>}
            {!triggerId && <TableHead>触发器</TableHead>}
            <TableHead>开始时间</TableHead>
            <TableHead className="text-right">耗时</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {runs.map((run) => (
            <TableRow
              key={run.id}
              className="cursor-pointer hover:bg-muted/50"
              onClick={() =>
                navigate(
                  `/pipelines/${run.pipeline_id}/triggers/${run.trigger_id}/runs/${run.id}`
                )
              }
            >
              <TableCell className="text-right tabular-nums">{run.id}</TableCell>
              <TableCell>
                <StatusBadge status={run.status} />
              </TableCell>
              {!pipelineId && (
                <TableCell>
                  <Link
                    to={`/pipelines/${run.pipeline_id}`}
                    className="link--arrow"
                    title="查看流水线详情"
                    onClick={(event) => event.stopPropagation()}
                  >
                    {run.pipeline_id}
                  </Link>
                </TableCell>
              )}
              {!triggerId && (
                <TableCell>
                  <Link
                    to={`/pipelines/${run.pipeline_id}/triggers/${run.trigger_id}`}
                    className="link--arrow"
                    title="查看触发器详情"
                    onClick={(event) => event.stopPropagation()}
                  >
                    {getTriggerDisplayName(
                      run.trigger_id,
                      pipelinesById.get(run.pipeline_id),
                      allSchedules,
                      run.pipeline_id
                    )}
                  </Link>
                </TableCell>
              )}
              <TableCell title={run.status === 'queued' ? undefined : formatDateTime(run.start_time, true)}>
                <span>
                  {run.status === 'queued' ? '等待启动' : differenceInDays(new Date(), run.start_time) <= 1
                    ? formatDistanceToNow(run.start_time, {
                        addSuffix: true,
                        includeSeconds: true,
                        locale: zhCN,
                      })
                    : formatDateTime(run.start_time)}
                </span>
                {run.status === 'queued' && run.scheduled_for && (
                  <span className="block text-xs text-muted-foreground">
                    计划于 {formatDateTime(run.scheduled_for)}
                  </span>
                )}
              </TableCell>
              <TableCell className="text-right">
                {run.status === 'queued' ? '—' : run.status !== 'running' ? (
                  <span className="tabular-nums">
                    {formatDuration(run.duration)}
                  </span>
                ) : (
                  <Timer elapsedMs={run.duration} />
                )}
              </TableCell>
            </TableRow>
          ))}

          {(query.isFetching || query.isPending) && (
            <TableLoader columns={numberOfColumns} />
          )}

          {query.isError && (
            <TableRow>
              <TableCell colSpan={numberOfColumns}>
                <ErrorAlert query={query} />
              </TableCell>
            </TableRow>
          )}
        </TableBody>
      </Table>

      {isGlobal && (
        <Dialog
          isOpen={confirmClear}
          title="清空运行记录"
          onClose={() => setConfirmClear(false)}
          footer={
            <>
              <Button
                variant="outline"
                onClick={() => setConfirmClear(false)}
                disabled={clearMutation.isPending}
              >
                取消
              </Button>
              <Button
                variant="destructive"
                disabled={clearMutation.isPending}
                onClick={async () => {
                  try {
                    const res = await clearMutation.mutateAsync()
                    queryClient.invalidateQueries({ queryKey: ['runs'] })
                    setConfirmClear(false)
                    setToast(`已清空 ${res.deleted} 条运行记录`)
                  } catch {
                    // leave the dialog open on error (clearMutation.error set)
                  }
                }}
              >
                {clearMutation.isPending ? (
                  <>
                    <TrashIcon className="h-4 w-4 mr-2 animate-spin" />
                    清空中…
                  </>
                ) : (
                  <>
                    <TrashIcon className="h-4 w-4 mr-2" />
                    确认清空
                  </>
                )}
              </Button>
            </>
          }
        >
          <span>
            将删除所有<strong>已结束</strong>的运行记录及其磁盘文件,运行中的保留。不可撤销。
          </span>
        </Dialog>
      )}

      {toast && (
        <div className="fixed bottom-6 right-6 z-[60]">
          <Card className="flex items-center gap-2 px-4 py-3 shadow-lg">
            <CheckCircleIcon className="h-5 w-5 text-emerald-500" />
            <span>{toast}</span>
          </Card>
        </div>
      )}
    </Card>
  )
}

export default RunsList
