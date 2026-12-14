import { useQuery } from '@tanstack/react-query'
import { PlayIcon } from '@heroicons/react/24/outline'
import { useState } from 'react'
import { useParams } from 'react-router'

import ManualRunDialog from '@/components/ManualRunDialog'
import ServiceControls from '@/components/ServiceControls'
import PipelineStartPlan from '@/components/PipelineStartPlan'
import RunsList from '@/components/RunsList'
import StagesList from '@/components/StagesList'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { getPipeline, listRuns } from '@/repository'

/**
 * Wraps children in a truncate box whose width is bounded by its flex context
 * (set flex-1 / max-w on the parent), and shows the full text in a hover
 * bubble that follows the cursor and is centered on it horizontally.
 */
const Truncatable: React.FC<{
  full: string
  className?: string
  children: React.ReactNode
}> = ({ full, className, children }) => {
  const [pos, setPos] = useState<{ x: number; y: number } | null>(null)

  return (
    <div
      className={`relative min-w-0 ${className ?? ''}`}
      onMouseMove={(e) => setPos({ x: e.clientX, y: e.clientY })}
      onMouseLeave={() => setPos(null)}
    >
      <div className="min-w-0 truncate">{children}</div>
      {pos && (
        <span
          className="pointer-events-none fixed z-50 max-w-xs -translate-x-1/2 whitespace-normal rounded-md bg-foreground px-2 py-1 text-xs text-background shadow-lg"
          style={{ left: pos.x, top: pos.y + 16 }}
        >
          {full}
        </span>
      )}
    </div>
  )
}

const PipelineView: React.FC = () => {
  const urlParams = useParams()
  const pipelineId = urlParams.pipelineId as string
  const [manualOpen, setManualOpen] = useState(false)

  const pipelineQuery = useQuery(getPipeline(pipelineId))
  const runsQuery = useQuery(listRuns(pipelineId))

  if (pipelineQuery.isPending) return <div>加载中…</div>

  if (pipelineQuery.isError) return <div>发生错误</div>

  const pipeline = pipelineQuery.data

  return (
    <div>
      <div className="mb-6 flex items-start justify-between gap-4">
        <div className="min-w-0">
          <h1 className="truncate text-2xl font-semibold tracking-tight">
            {pipeline.pipeline_type === 'service' ? '服务型流水线' : '脚本型流水线'} {pipeline.name}
          </h1>
          {pipeline.description && (
            <p className="mt-1 text-sm text-muted-foreground">
              {pipeline.description}
            </p>
          )}
        </div>

        <div className="shrink-0">
          {pipeline.pipeline_type === 'service' ? <ServiceControls pipeline={pipeline} /> : <Button onClick={() => setManualOpen(true)}>
            <PlayIcon className="h-4 w-4" />
            手动运行
          </Button>}
        </div>
      </div>

      <ManualRunDialog
        pipeline={pipeline}
        open={manualOpen}
        onOpenChange={setManualOpen}
      />

      {/* Hero: ordered stage scripts (upload / reorder / per-stage timing) */}
      <div className="mt-6">
        <StagesList pipeline={pipeline} />
      </div>

      {/* Pipeline-level start time (encapsulated one-shot schedule) + recent runs */}
      <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-2">
        <PipelineStartPlan pipeline={pipeline} />

        <Card className="p-6">
          <h3 className="text-base font-semibold leading-none tracking-tight">最近运行</h3>
          <div className="mt-2">
            <RunsList query={runsQuery} pipelineId={pipelineId} />
          </div>
        </Card>
      </div>
    </div>
  )
}

export default PipelineView
