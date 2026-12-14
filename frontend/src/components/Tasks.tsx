import { useState } from 'react'
import { TableCellsIcon } from '@heroicons/react/24/outline'

import { Pipeline, PipelineRun } from '@/types'
import { STATUS_ICONS } from '@/utils'
import { formatDuration } from '@/utils/duration'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { TintedIcon } from '@/components/ui/tinted-icon'
import { cn } from '@/lib/utils'
import { STATUS_TOKEN, getTaskColor } from '@/lib/status'
import DataViewerDialog from './DataViewerDialog'

interface Props {
  pipeline: Pipeline
  run: PipelineRun
}

const RunsTasksList: React.FC<Props> = ({ pipeline, run }) => {
  const [viewDataDialog, setViewDataDialog] = useState<string | undefined>()

  return (
    <Card className="p-5">
      <DataViewerDialog
        runId={run.id}
        taskId={viewDataDialog || ''}
        open={!!viewDataDialog}
        onClose={() => setViewDataDialog(undefined)}
      />

      <h3 className="text-base font-semibold leading-none tracking-tight">任务</h3>

      <ul className="mt-3 divide-y">
        {pipeline.tasks.map((task, i) => {
          const status = run.tasks_run?.[i]?.status ?? 'pending'
          const duration = run.tasks_run?.[i]?.duration
          return (
            <li key={task.id} className="flex items-center gap-3 py-3">
              <TintedIcon icon={STATUS_ICONS[status]} tone={STATUS_TOKEN[status]} />
              <span className={cn('h-2 w-2 shrink-0 rounded-full', getTaskColor(task, i).dot)} />
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-semibold">{task.name}</p>
                {task.description && (
                  <p className="truncate text-sm text-muted-foreground">{task.description}</p>
                )}
              </div>
              {duration !== undefined && (
                <span className="shrink-0 text-xs tabular-nums text-muted-foreground">
                  {formatDuration(duration)}
                </span>
              )}
              {run.tasks_run?.[i]?.has_output && (
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => setViewDataDialog(task.id)}
                >
                  <TableCellsIcon className="h-4 w-4 mr-2" />
                  数据
                </Button>
              )}
            </li>
          )
        })}
      </ul>
    </Card>
  )
}

export default RunsTasksList
