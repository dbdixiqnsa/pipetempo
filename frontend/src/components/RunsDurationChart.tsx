import { UseQueryResult } from '@tanstack/react-query'
import { HTTPError } from 'ky'

import { Card } from '@/components/ui/card'
import { MiniAreaChart } from '@/components/ui/area-chart'
import { Skeleton } from '@/components/ui/skeleton'
import { PipelineRun } from '../types'
import { formatDuration } from '@/utils/duration'
import ErrorAlert from './queries/Error'

interface Props {
  query: UseQueryResult<PipelineRun[], HTTPError>
}

const Loader = () => (
  <Card className="p-5">
    <p className="text-sm text-muted-foreground">平均耗时</p>
    <Skeleton className="mt-2 h-8 w-24" />
    <Skeleton className="mt-6 h-28 w-full" />
  </Card>
)

const RunsDurationChart: React.FC<Props> = ({ query }) => {
  if (query.isPending) {
    return <Loader />
  }

  if (query.isError) {
    return (
      <Card className="p-5">
        <ErrorAlert query={query} />
      </Card>
    )
  }

  const successfulRuns = query.data
    .filter((run) => run.status === 'completed')
    .reverse()

  const avgDuration =
    successfulRuns.reduce((total, current) => total + current.duration, 0) /
      successfulRuns.length || 0

  return (
    <Card className="p-5">
      <p className="text-sm text-muted-foreground">平均耗时</p>
      <div className="mt-2 text-3xl font-semibold tabular-nums tracking-tight">
        {formatDuration(avgDuration)}
      </div>

      {successfulRuns.length > 0 ? (
        <MiniAreaChart
          data={successfulRuns}
          xKey="id"
          yKey="duration"
          valueFormatter={formatDuration}
          className="mt-6"
        />
      ) : (
        <p className="mt-6 text-center text-sm text-muted-foreground">暂无数据</p>
      )}
    </Card>
  )
}

export default RunsDurationChart
