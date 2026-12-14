import { useQuery } from '@tanstack/react-query'
import { useParams } from 'react-router'

import Breadcrumbs from '@/components/Breadcrumbs'
import { getPipeline, listSchedules } from '@/repository'
import { getTriggerDisplayName } from '@/utils/trigger'

/**
 * Breadcrumbs for the current route, rendered in the Topbar by AppShell.
 *
 * The breadcrumb is a pure function of the URL (pipeline / trigger / run), so
 * it lives at the layout level instead of being published by each page. The
 * pipeline + schedules queries are cached — the page already fetched them — so
 * this adds no extra requests. On non-pipeline routes (home, etc.) it renders
 * nothing.
 */
export const RouteBreadcrumbs = () => {
  const params = useParams()
  const pipelineId = params.pipelineId
  const triggerId = params.triggerId
  const runId = params.runId ? Number(params.runId) : undefined

  const pipelineQuery = useQuery(getPipeline(pipelineId ?? ''))
  // Schedules only matter for labelling a trigger segment, so skip the request
  // on the pipeline page (where there is no trigger).
  const schedulesQuery = useQuery({
    ...listSchedules(pipelineId ?? ''),
    enabled: !!pipelineId && !!triggerId,
  })

  if (!pipelineId) return null

  const pipeline = pipelineQuery.data
  // getPipeline seeds an empty placeholder until the real row resolves; treat
  // that (or a missing row) as "loading" and show the root trail only, so the
  // name fills in without a layout jump.
  if (!pipeline || !pipeline.id) {
    return <Breadcrumbs pipeline={{ id: pipelineId, name: pipelineId }} />
  }

  const displayName = triggerId
    ? getTriggerDisplayName(triggerId, pipeline, schedulesQuery.data ?? [], pipelineId)
    : undefined

  return (
    <Breadcrumbs
      pipeline={pipeline}
      trigger={triggerId ? { id: triggerId, name: displayName ?? triggerId } : undefined}
      run={triggerId && runId ? { id: runId } : undefined}
    />
  )
}
