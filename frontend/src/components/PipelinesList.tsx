import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { Link } from 'react-router'
import { ArrowRightIcon, MagnifyingGlassIcon, TrashIcon } from '@heroicons/react/24/outline'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { MultiSelect } from '@/components/ui/multi-select'
import { Skeleton } from '@/components/ui/skeleton'
import Dialog from './Dialog'
import CreatePipelineDialog from './CreatePipelineDialog'
import EditPipelineDialog from './EditPipelineDialog'
import ManualRunDialog from './ManualRunDialog'
import PipelineCard, { type PipelineAggregates } from './PipelineCard'
import { deletePipeline, listPipelines, listRuns } from '@/repository'
import type { Pipeline, PipelineRun } from '@/types'

const STATUS_OPTIONS = [
  { value: 'running', label: '运行中', toneClass: 'bg-info' },
  { value: 'failed', label: '有失败', toneClass: 'bg-danger' },
  { value: 'idle', label: '空闲', toneClass: 'bg-muted-foreground' },
]

const SCHEDULE_OPTIONS = [
  { value: 'scheduled', label: '有定时计划', toneClass: 'bg-success' },
  { value: 'manual', label: '仅手动', toneClass: 'bg-muted-foreground' },
]

const PipelinesList: React.FC<{ maxItems?: number }> = ({ maxItems }) => {
  const queryClient = useQueryClient()
  const pipelinesQ = useQuery(listPipelines())
  const runsQ = useQuery(listRuns())
  const deleteMutation = useMutation(deletePipeline())
  const [toDelete, setToDelete] = useState<{ id: string; name: string } | null>(null)
  const [manualTarget, setManualTarget] = useState<Pipeline | null>(null)
  const [editTarget, setEditTarget] = useState<Pipeline | null>(null)
  // /pipelines filtering (the dashboard maxItems view does not filter)
  const [query, setQuery] = useState('')
  const [statusFilter, setStatusFilter] = useState<string[]>([])
  const [scheduleFilter, setScheduleFilter] = useState<string[]>([])

  const aggregates = useMemo(() => {
    const byPipe = new Map<string, PipelineAggregates>()
    for (const r of (runsQ.data ?? []) as PipelineRun[]) {
      const a = byPipe.get(r.pipeline_id) ?? { total: 0, completed: 0, failed: 0, running: 0 }
      a.total++
      if (r.status === 'completed') a.completed++
      else if (r.status === 'failed') a.failed++
      else if (r.status === 'running') a.running++
      if (!a.lastRun || r.start_time > a.lastRun.start_time) a.lastRun = r
      byPipe.set(r.pipeline_id, a)
    }
    return byPipe
  }, [runsQ.data])

  const pipelines = pipelinesQ.data ?? []

  // Dashboard mode (maxItems set): prioritize running pipelines, then upcoming
  // ones (soonest first), then everything else; cap to maxItems and surface a
  // "view more" link when truncated. The full /pipelines page passes no
  // maxItems and shows all pipelines in their original order.
  const { visible, overflow } = useMemo(() => {
    // /pipelines page: narrow by the active filters (no sort, no cap).
    if (!maxItems) {
      const q = query.trim().toLowerCase()
      return {
        visible: pipelines.filter((p) => {
          if (q && !`${p.name} ${p.description} ${p.id}`.toLowerCase().includes(q)) return false
          if (statusFilter.length) {
            const ag = aggregates.get(p.id)
            const tags: string[] = []
            const running = p.pipeline_type === 'service' ? !!p.active_run : !!ag?.running
            if (running) tags.push('running')
            if (ag && ag.failed > 0) tags.push('failed')
            if (p.pipeline_type === 'service' ? !running : !ag?.total) tags.push('idle')
            if (!statusFilter.some((s) => tags.includes(s))) return false
          }
          if (scheduleFilter.length) {
            const tag = p.hasTrigger() ? 'scheduled' : 'manual'
            if (!scheduleFilter.includes(tag)) return false
          }
          return true
        }),
        overflow: 0,
      }
    }

    // Dashboard mode (maxItems): prioritize running, then upcoming (soonest
    // first), then the rest; cap to maxItems and surface "view more".
    const now = Date.now()
    const running: Pipeline[] = []
    const upcoming: { p: Pipeline; nft: Date }[] = []
    const other: Pipeline[] = []
    for (const p of pipelines) {
      if (p.pipeline_type === 'service' ? p.active_run : aggregates.get(p.id)?.running) {
        running.push(p)
      } else {
        const nft = p.getNextFireTime()
        if (nft && nft.getTime() > now) upcoming.push({ p, nft })
        else other.push(p)
      }
    }
    upcoming.sort((a, b) => a.nft.getTime() - b.nft.getTime())
    const sorted = [...running, ...upcoming.map((u) => u.p), ...other]
    return {
      visible: sorted.slice(0, maxItems),
      overflow: Math.max(0, sorted.length - maxItems),
    }
  }, [pipelines, aggregates, maxItems, query, statusFilter, scheduleFilter])

  const hasFilter = !!(query.trim() || statusFilter.length || scheduleFilter.length)
  const clearFilters = () => {
    setQuery('')
    setStatusFilter([])
    setScheduleFilter([])
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h2 className="text-lg font-semibold tracking-tight">流水线</h2>
        <CreatePipelineDialog />
      </div>

      {pipelinesQ.isPending && <Skeleton className="h-8 w-40" />}
      {pipelinesQ.isError && <p className="text-sm text-danger">发生错误</p>}

      {!maxItems && (
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative">
            <MagnifyingGlassIcon className="pointer-events-none absolute left-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
            <Input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="搜索名称、描述或 ID"
              className="h-9 w-56 pl-8"
            />
          </div>
          <div className="w-36">
            <MultiSelect
              options={STATUS_OPTIONS}
              value={statusFilter}
              onValueChange={setStatusFilter}
              placeholder="运行状态"
            />
          </div>
          <div className="w-36">
            <MultiSelect
              options={SCHEDULE_OPTIONS}
              value={scheduleFilter}
              onValueChange={setScheduleFilter}
              placeholder="调度"
            />
          </div>
          {hasFilter && (
            <Button variant="ghost" size="sm" onClick={clearFilters} className="h-9">
              清除
            </Button>
          )}
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
        {visible.map((p) => (
          <PipelineCard
            key={p.id}
            pipeline={p}
            aggregates={aggregates.get(p.id)}
            onManualRun={(pipeline) => setManualTarget(pipeline)}
            onEdit={(pipeline) => setEditTarget(pipeline)}
            onDelete={(pipeline) => setToDelete({ id: pipeline.id, name: pipeline.name })}
          />
        ))}
      </div>

      {overflow > 0 && (
        <div className="flex justify-center">
          <Button variant="outline" size="sm" asChild>
            <Link to="/pipelines">
              查看更多（共 {pipelines.length} 条）
              <ArrowRightIcon className="h-4 w-4" />
            </Link>
          </Button>
        </div>
      )}

      {pipelines.length === 0 && !pipelinesQ.isPending && (
        <div className="rounded-2xl border border-dashed border-border p-8 text-center">
          <p className="text-sm italic text-muted-foreground">
            暂无流水线。点击右上角“创建流水线”新建一条，然后上传 Python 脚本作为阶段。
          </p>
        </div>
      )}

      {!maxItems && pipelines.length > 0 && visible.length === 0 && hasFilter && (
        <div className="rounded-2xl border border-dashed border-border p-8 text-center">
          <p className="text-sm italic text-muted-foreground">没有匹配的流水线。</p>
          <Button variant="outline" size="sm" className="mt-3" onClick={clearFilters}>
            清除筛选
          </Button>
        </div>
      )}

      <ManualRunDialog pipeline={manualTarget} open={!!manualTarget} onOpenChange={(o) => !o && setManualTarget(null)} />

      <EditPipelineDialog pipeline={editTarget} open={!!editTarget} onOpenChange={(o) => !o && setEditTarget(null)} />

      <Dialog isOpen={!!toDelete} title={`删除 ${toDelete?.name ?? ''}`} onClose={() => setToDelete(null)}>
        <div style={{ width: 350 }}>
          <p className="text-sm">
            确定删除该流水线？此操作会移除其全部阶段脚本、调度、运行历史和磁盘文件，且不可撤销。
          </p>
          {deleteMutation.error?.message && (
            <p className="mt-2 text-sm text-danger">{deleteMutation.error.message}</p>
          )}
        </div>
        <div className="mt-6 flex justify-end gap-3">
          <Button variant="outline" onClick={() => setToDelete(null)} disabled={deleteMutation.isPending}>
            取消
          </Button>
          <Button
            variant="destructive"
            disabled={deleteMutation.isPending}
            onClick={async () => {
              if (!toDelete) return
              try {
                await deleteMutation.mutateAsync(toDelete.id)
                await queryClient.invalidateQueries({ queryKey: ['pipelines'] })
                setToDelete(null)
              } catch (e) {
                console.error(e)
              }
            }}
          >
            <TrashIcon className="h-4 w-4" />
            {deleteMutation.isPending ? '删除中…' : '删除'}
          </Button>
        </div>
      </Dialog>
    </div>
  )
}

export default PipelinesList
