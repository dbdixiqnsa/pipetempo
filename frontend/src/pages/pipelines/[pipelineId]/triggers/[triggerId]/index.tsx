import { useQuery, useMutation } from '@tanstack/react-query'
import { PlayIcon } from '@heroicons/react/24/outline'
import { useNavigate, useParams } from 'react-router'
import React, { useState } from 'react'

import TriggerParamsDialog from '@/components/TriggerParamsDialog'
import ManualRunDialog from '@/components/ManualRunDialog'
import ServiceControls from '@/components/ServiceControls'
import RunsDurationChart from '@/components/RunsDurationChart'
import RunsList from '@/components/RunsList'
import RunsStatusChart from '@/components/RunsStatusChart'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { MANUAL_TRIGGER } from '@/constants'
import { getPipeline, listRuns, listSchedules, runPipeline } from '@/repository'
import { Trigger } from '@/types'
import { describeSchedule, getTriggerDisplayName } from '@/utils/trigger'
import PipelineHttpRun from '@/components/help/PipelineHttpRun'

const TriggerView: React.FC = () => {
  const navigate = useNavigate()
  const urlParams = useParams()
  const pipelineId = urlParams.pipelineId as string
  const triggerId = urlParams.triggerId as string
  const [manualOpen, setManualOpen] = useState(false)

  const pipelineQuery = useQuery(getPipeline(pipelineId))

  const runsQuery = useQuery({
    ...listRuns(pipelineId, triggerId),
    enabled: !!triggerId,
  })
  const schedulesQuery = useQuery(listSchedules(pipelineId))

  const runPipelineMutation = useMutation({
    ...runPipeline(pipelineId, triggerId),
    onSuccess(data) {
      navigate(
        `/pipelines/${data.pipeline_id}/triggers/${data.trigger_id}/runs/${data.id}`
      )
    },
  })

  if (pipelineQuery.isPending) return <div>加载中…</div>

  if (pipelineQuery.isError) return <div>发生错误</div>

  const pipeline = pipelineQuery.data

  const isManualTrigger = triggerId === MANUAL_TRIGGER.id
  const trigger: Trigger | undefined = !isManualTrigger
    ? pipeline.triggers.find((trigger) => trigger.id === triggerId)
    : MANUAL_TRIGGER

  if (!trigger) {
    return <div>未找到触发器</div>
  }

  // Resolve a Chinese display name + schedule label from the trigger's
  // condition (manual -> 手动运行; UI schedule -> 每天 …/每 N 小时/一次性 …).
  const schedules = schedulesQuery.data ?? []
  const schedule = schedules.find((s) => s.trigger_id === triggerId)
  const displayName = getTriggerDisplayName(triggerId, pipeline, schedules)
  const scheduleLabel = schedule
    ? describeSchedule(schedule)
    : isManualTrigger
      ? '手动触发'
      : trigger.schedule ?? '—'

  const runTriggerButton = isManualTrigger ? (
    <Button size="sm" onClick={() => setManualOpen(true)}>
      <PlayIcon className="h-4 w-4" />
      手动运行
    </Button>
  ) : (
    <Button
      size="sm"
      variant="outline"
      disabled={runPipelineMutation.isPending}
      onClick={() => {
        runPipelineMutation.mutateAsync()
      }}
    >
      <PlayIcon className="h-4 w-4" />
      运行
    </Button>
  )

  return (
    <div className="space-y-6">
      <div>
        <div className="flex flex-col gap-2 md:flex-row md:items-center md:justify-between">
          <div className="min-w-0">
            <h1 className="truncate text-xl font-semibold tracking-tight">
              触发器 {displayName}
            </h1>
            {trigger.description && (
              <p className="mt-1 truncate text-sm text-muted-foreground">
                {trigger.description}
              </p>
            )}
          </div>
          {pipeline.pipeline_type === 'service' ? <ServiceControls pipeline={pipeline} /> : runTriggerButton}
        </div>
      </div>

      <div className="grid grid-cols-1 gap-6 md:grid-cols-2 lg:grid-cols-3">
        <Card className="flex flex-col p-5">
          <h3 className="text-base font-semibold leading-none tracking-tight">
            {displayName}
          </h3>
          {trigger.description && (
            <p className="mt-1.5 text-sm text-muted-foreground">
              {trigger.description}
            </p>
          )}

          <div className="grow" />

          <div className="divide-y">
            <div className="flex items-center justify-between gap-4 py-3">
              <span className="text-sm text-muted-foreground">调度计划</span>
              <span className="text-right font-medium">{scheduleLabel}</span>
            </div>

            <div className="flex items-center justify-between gap-4 py-3">
              <span className="text-sm text-muted-foreground">参数</span>
              {trigger.params ? (
                <TriggerParamsDialog trigger={trigger} />
              ) : (
                <span className="italic text-muted-foreground">无参数</span>
              )}
            </div>

            <div className="flex items-center justify-between gap-4 py-3">
              <span className="text-sm text-muted-foreground">运行地址</span>
              <PipelineHttpRun pipelineId={pipelineId} triggerId={triggerId} />
            </div>
          </div>
        </Card>

        <RunsStatusChart subject="触发器" query={runsQuery} />

        <RunsDurationChart query={runsQuery} />
      </div>

      <RunsList query={runsQuery} pipelineId={pipelineId} triggerId={triggerId} />

      {isManualTrigger && (
        <ManualRunDialog
          pipeline={pipeline}
          open={manualOpen}
          onOpenChange={setManualOpen}
        />
      )}
    </div>
  )
}

export default TriggerView
