import { PlayIcon, StopCircleIcon } from '@heroicons/react/24/outline'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'
import { toast } from 'sonner'

import { runPipeline, stopRun } from '@/repository'
import type { Pipeline } from '@/types'
import Dialog from './Dialog'
import { Button } from './ui/button'

export default function ServiceControls({ pipeline }: { pipeline: Pipeline }) {
  const client = useQueryClient()
  const active = pipeline.active_run
  const [stopId, setStopId] = useState<number | null>(null)
  const refresh = () => Promise.all([
    client.invalidateQueries({ queryKey: ['pipelines'] }),
    client.invalidateQueries({ queryKey: ['pipeline', pipeline.id] }),
    client.invalidateQueries({ queryKey: ['runs'] }),
  ])
  const start = useMutation({
    ...runPipeline(pipeline.id),
    onError: error => toast.error(error.data?.data?.detail || error.message),
    onSettled: refresh,
  })
  const stop = useMutation({
    ...stopRun(stopId ?? 0),
    onSuccess: () => setStopId(null),
    onError: error => toast.error(error.data?.data?.detail || error.message),
    onSettled: refresh,
  })
  const status = active
    ? { pending: '启动中', running: '运行中', stopping: '停止中' }[active.status]
    : '已停止'
  return (
    <div className="flex items-center gap-2">
      {active ? (
        <Link className="text-xs text-primary hover:underline" aria-live="polite" title={`查看运行 #${active.id} 和日志`}
          to={`/pipelines/${pipeline.id}/triggers/${active.trigger_id}/runs/${active.id}`}>{status}</Link>
      ) : <span className="text-xs text-muted-foreground">{status}</span>}
      {active ? (
        <Button size="sm" variant="outline" disabled={active.status === 'stopping' || stop.isPending}
          onClick={() => setStopId(active.id)}>
          <StopCircleIcon className="h-4 w-4" />停止服务
        </Button>
      ) : (
        <Button size="sm" variant="outline" disabled={start.isPending || !pipeline.tasks.length}
          onClick={() => start.mutate()}>
          <PlayIcon className="h-4 w-4" />启动服务
        </Button>
      )}
      <Dialog isOpen={stopId !== null} title="停止服务"
        onClose={() => { if (!stop.isPending) setStopId(null) }}
        footer={<>
          <Button variant="outline" disabled={stop.isPending} onClick={() => setStopId(null)}>取消</Button>
          <Button variant="destructive" disabled={stop.isPending || stopId !== active?.id}
            onClick={() => stop.mutate()}>确认停止</Button>
        </>}>
        <p className="text-sm">
          停止「{pipeline.name}」的运行 #{stopId} 将中断该实例正在处理的请求。
          {pipeline.hasTrigger() && '已启用的运行计划仍会按时启动服务。'}
        </p>
      </Dialog>
    </div>
  )
}
