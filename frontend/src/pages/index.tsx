import { useQuery } from '@tanstack/react-query'
import { useMemo } from 'react'
import {
  ArrowPathIcon,
  CheckCircleIcon,
  ExclamationTriangleIcon,
  QueueListIcon,
} from '@heroicons/react/24/outline'
import { StatTile } from '@/components/ui/stat-tile'
import PipelinesList from '@/components/PipelinesList'
import RunsList from '@/components/RunsList'
import { getResourceStatus, listPipelines, listRuns } from '@/repository'

const startOfToday = () => {
  const d = new Date()
  d.setHours(0, 0, 0, 0)
  return d
}

const HomePage: React.FC = () => {
  const runsQ = useQuery(listRuns())
  const pipelinesQ = useQuery(listPipelines())
  const resources = useQuery(getResourceStatus())
  const runs = runsQ.data ?? []

  const stats = useMemo(() => {
    const today = startOfToday().getTime()
    const services = (pipelinesQ.data ?? []).filter(p => p.pipeline_type === 'service')
    const serviceIds = new Set(services.map(p => p.id))
    const running = runs.filter(r => r.status === 'running' && !serviceIds.has(r.pipeline_id)).length
      + services.filter(p => p.active_run?.status === 'running').length
    const failedToday = runs.filter(
      (r) => r.status === 'failed' && r.start_time.getTime() >= today
    ).length
    const finished = runs.filter((r) => r.status === 'completed' || r.status === 'failed')
    const successRate = finished.length
      ? (finished.filter((r) => r.status === 'completed').length / finished.length) * 100
      : null
    return { running, failedToday, successRate }
  }, [runs, pipelinesQ.data])

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">仪表盘</h1>
        <p className="text-sm text-muted-foreground">流水线与运行概览</p>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatTile label="流水线" value={pipelinesQ.data?.length ?? '—'} icon={QueueListIcon} />
        <StatTile
          label="运行中"
          icon={ArrowPathIcon}
          value={
            <span className="flex items-center gap-2">
              {stats.running}
              {stats.running > 0 && (
                <span className="relative flex h-2.5 w-2.5">
                  <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-info opacity-75" />
                  <span className="relative inline-flex h-2.5 w-2.5 rounded-full bg-info" />
                </span>
              )}
            </span>
          }
        />
        <StatTile
          label="今日失败"
          value={stats.failedToday}
          icon={ExclamationTriangleIcon}
          hint={stats.failedToday > 0 ? <span className="text-danger">近 24h</span> : <span>近 24h</span>}
        />
        <StatTile
          label="成功率"
          icon={CheckCircleIcon}
          value={stats.successRate == null ? '—' : `${stats.successRate.toFixed(1)}%`}
          hint={<span>全部已结束运行</span>}
        />
      </div>

      <section aria-label="服务器资源" className="flex flex-wrap items-center gap-x-5 gap-y-2 rounded-md border bg-card px-4 py-3 text-sm">
        <h2 className="font-semibold">服务器资源</h2>
        {resources.isError ? <span className="text-warning">资源指标获取失败</span> : resources.data ? <>
          <span className={resources.data.cpu_high ? 'text-warning' : ''}>CPU {resources.data.cpu_percent}%</span>
          <span className={resources.data.memory_high ? 'text-warning' : ''}>内存 {resources.data.memory_percent}%</span>
          <span>活动运行 {resources.data.active_runs}</span>
          <span>单次上限 {resources.data.run_memory_limit_mb} MiB</span>
        </> : <span className="text-muted-foreground">采样中…</span>}
      </section>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-5">
        <div className="lg:col-span-3">
          <PipelinesList maxItems={9} />
        </div>
        <div className="lg:col-span-2">
          <RunsList query={runsQ} />
        </div>
      </div>
    </div>
  )
}

export default HomePage
