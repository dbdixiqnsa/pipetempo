import { UseQueryResult } from '@tanstack/react-query'
import { HTTPError } from 'ky'

import { Card } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { Tracker, type TrackerDatum } from '@/components/ui/tracker'
import { STATUS_LABEL, STATUS_TOKEN } from '@/lib/status'
import { PipelineRun, PipelineRunStatus } from '../types'
import ErrorAlert from './queries/Error'

interface Props {
  query: UseQueryResult<PipelineRun[], HTTPError>
  subject: string
}

// Map each run status → a bg-* class for the Tracker bars. Driven by the
// semantic token (STATUS_TOKEN) so all five statuses are covered:
//   success→bg-success, danger→bg-danger, info→bg-info, muted→bg-muted-foreground/40
const TONE_CLASS_FOR_TOKEN: Record<typeof STATUS_TOKEN[PipelineRunStatus], string> = {
  success: 'bg-success',
  danger: 'bg-danger',
  info: 'bg-info',
  warning: 'bg-warning',
  muted: 'bg-muted-foreground/40',
}

export const toneClassForStatus = (status: PipelineRunStatus): string =>
  TONE_CLASS_FOR_TOKEN[STATUS_TOKEN[status]]

const Loader = () => (
  <Card className="p-5">
    <p className="text-sm text-muted-foreground">成功运行</p>
    <Skeleton className="mt-2 h-8 w-24" />
    <p className="mt-4 text-sm text-muted-foreground">健康度</p>
    <div className="mt-2 flex gap-1">
      {Array.from({ length: 8 }).map((_, i) => (
        <Skeleton key={i} className="h-8 flex-1" />
      ))}
    </div>
    <div className="mt-2 flex justify-between">
      <Skeleton className="h-4 w-20" />
      <Skeleton className="h-4 w-20" />
    </div>
  </Card>
)

const RunsStatusChart: React.FC<Props> = ({ query, subject }) => {
  if (query.isPending || query.isFetching) {
    return <Loader />
  }

  if (query.isError) {
    return (
      <Card className="p-5">
        <ErrorAlert query={query} />
      </Card>
    )
  }

  const runs = [...query.data].reverse()
  const successfulRuns = runs.filter((run) => run.status === 'completed')

  const successPercentage = (successfulRuns.length / runs.length) * 100 || 0

  const fromDate = runs[0]?.start_time
  const toDate = runs[runs.length - 1]?.start_time

  const data: TrackerDatum[] = runs.map((run) => ({
    key: run.id,
    toneClass: toneClassForStatus(run.status),
    tooltip: `#${run.id} ${STATUS_LABEL[run.status]}`,
  }))

  return (
    <Card className="p-5">
      <p className="text-sm text-muted-foreground">成功运行</p>
      <div className="mt-2 text-3xl font-semibold tabular-nums tracking-tight">
        {successPercentage.toFixed(1)} <span className="text-lg">%</span>
      </div>

      {runs.length ? (
        <>
          <p className="mt-4 text-sm text-muted-foreground">{subject}健康度</p>
          <Tracker className="mt-2" data={data} />
        </>
      ) : (
        <p className="mt-8 text-center text-sm italic text-muted-foreground">
          该{subject}暂无运行记录
        </p>
      )}
      <div className="mt-2 flex justify-between text-sm text-muted-foreground">
        <span>{fromDate && fromDate.toDateString()}</span>
        <span>{toDate && toDate.toDateString()}</span>
      </div>
    </Card>
  )
}

export default RunsStatusChart
