export type PipelineRunStatus =
  | 'queued'
  | 'pending'
  | 'running'
  | 'completed'
  | 'failed'
  | 'cancelled'
  | 'skipped'
export type LogLevel = 'DEBUG' | 'INFO' | 'WARNING' | 'ERROR'

export interface LogEntry {
  id: number
  task: string
  level: LogLevel
  message: string
  timestamp: Date
  exc_info?: string
  loggerName: string
}

export interface Trigger {
  id: string
  name: string
  description?: string
  schedule?: string
  paused?: boolean
  params?: any
  next_fire_time?: Date
  is_ui_schedule?: boolean
}

export interface Task {
  id: string
  name: string
  description: string
}

export interface PipelineSchedule {
  id: number
  pipeline_id: string
  trigger_id: string
  trigger_type: 'date' | 'interval' | 'cron' | 'daily'
  config: Record<string, any>
  paused: boolean
  next_fire_time?: Date | null
}

export interface TaskTimingItem {
  task_id: string
  delay_seconds?: number | null
  start_at?: string | null
  enabled: boolean
}

export interface Stage {
  id: number
  pipeline_id: string
  order_index: number
  task_id: string // derived stable id "stage_<id>"; keys task-timing + run output
  task_name: string
  note: string | null
  original_filename: string
  status: 'ok' | 'error'
  last_error: string | null
  uploaded_at?: string | null
}

export type PipelineType = 'script' | 'service'
export interface ActiveServiceRun {
  id: number
  trigger_id: string
  status: 'pending' | 'running' | 'stopping'
}

export class Pipeline {
  constructor(
    public id: string,
    public name: string,
    public description: string,
    public tasks: Task[],
    public triggers: Trigger[],
    public is_uploaded: boolean = false,
    public pipeline_type: PipelineType = 'script',
    public active_run: ActiveServiceRun | null = null
  ) {}

  hasTrigger(): boolean {
    return this.triggers.some((trigger) => !!trigger.schedule)
  }

  getNextFireTime(): Date | undefined {
    const sortedTriggers = this.triggers
      .filter((trigger) => !!trigger.next_fire_time)
      .sort((a, b) => a.next_fire_time!.getTime() - b.next_fire_time!.getTime())

    const earliestTrigger = sortedTriggers[0]

    if (earliestTrigger) {
      return earliestTrigger.next_fire_time
    }
  }
}

export interface TaskRun {
  duration: number
  has_output: boolean
  status: PipelineRunStatus
  task_id: string
}

export interface PipelineRun {
  scheduled_for?: Date | null
  id: number
  status: PipelineRunStatus
  pipeline_id: string
  trigger_id: string
  start_time: Date
  duration: number
  tasks_run: TaskRun[]
}
