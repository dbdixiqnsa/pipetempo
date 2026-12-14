import { UseMutationOptions, UseQueryOptions } from '@tanstack/react-query'
import ky, { HTTPError, Options, TimeoutError } from 'ky'

import {
  LogEntry,
  Pipeline,
  PipelineType,
  PipelineRun,
  PipelineSchedule,
  Stage,
  TaskTimingItem,
} from './types'
import { syncServerTime } from './utils/serverTime'
import { JSONSchema7 } from 'json-schema'

interface BaseError {
  status: number
  data: any
}

interface Error422 extends BaseError {
  status: 422
  data: {
    detail: {
      loc: string[]
      msg: string
      type: string
    }[]
  }
}

type AllErrors = Error422

class PlomberyHttpError extends Error implements BaseError {
  data: any
  status: number

  constructor(message: string, status: number, data: AllErrors) {
    super(message)
    this.data = { data, status }
    this.status = status
  }
}

const DEFAULT_BASE_URL = import.meta.env.DEV
  ? 'http://localhost:8000/api'
  : `${window.location.protocol}//${window.location.host}/api`
const BASE_URL: string = import.meta.env.VITE_API_BASE_URL || DEFAULT_BASE_URL

const client = ky.create({
  prefixUrl: BASE_URL,
  redirect: 'follow',
  hooks: {
    // Keep the browser↔server clock offset fresh on every API response, so
    // skew-sensitive UI (countdowns) can track server time. See utils/serverTime.
    afterResponse: [
      (_request, _options, response) => {
        syncServerTime(response)
      },
    ],
  },
})

export const getApiUrl = (): string => BASE_URL

interface ResourceStatus {
  queued_runs: number
  cpu_percent: number
  memory_percent: number
  active_runs: number
  max_concurrent_runs: number | null
  run_memory_limit_mb: number
  cpu_high: boolean
  memory_high: boolean
  accepting_runs: boolean
}

export const getResourceStatus = (): UseQueryOptions<ResourceStatus, HTTPError> => ({
  queryKey: ['resources'],
  queryFn: () => get<ResourceStatus>('resources'),
  refetchInterval: 5000,
})

/**
 * Helper function to GET a JSON request
 */
const get = async <ResponseType = any>(
  url: string,
  request?: Omit<Options, 'method'>
): Promise<ResponseType> => {
  return (await client.get(url, request)).json<ResponseType>()
}

/**
 * Helper function to POST a JSON request
 */
const post = async <ResponseType = any>(
  url: string,
  request?: Options
): Promise<ResponseType> => {
  try {
    return await client.post(url, request).json<ResponseType>()
  } catch (e) {
    const error = e as HTTPError

    throw new PlomberyHttpError(
      error.message,
      error.response.status,
      await error.response.json()
    )
  }
}

/**
 * Helper function to PUT a JSON request
 */
const put = async <ResponseType = any>(
  url: string,
  request?: Options
): Promise<ResponseType> => {
  try {
    return await client.put(url, request).json<ResponseType>()
  } catch (e) {
    const error = e as HTTPError
    throw new PlomberyHttpError(
      error.message,
      error.response.status,
      await error.response.json()
    )
  }
}

/**
 * Helper function to PATCH a JSON request
 */
const patch = async <ResponseType = any>(
  url: string,
  request?: Options
): Promise<ResponseType> => {
  try {
    return await client.patch(url, request).json<ResponseType>()
  } catch (e) {
    const error = e as HTTPError
    throw new PlomberyHttpError(
      error.message,
      error.response.status,
      await error.response.json()
    )
  }
}

/**
 * Helper function to DELETE a resource
 */
const del = async (url: string): Promise<void> => {
  try {
    await client.delete(url)
  } catch (e) {
    const error = e as HTTPError
    let data: any
    try {
      data = await error.response.json()
    } catch {
      data = undefined
    }
    throw new PlomberyHttpError(
      data?.detail || `Delete failed (HTTP ${error.response.status})`,
      error.response.status,
      data
    )
  }
}

export const getWebsocketUrl = () => {
  const url = new URL(BASE_URL)
  url.pathname = url.pathname.replace(/api$/, '')
  return url
}

export const getPipelineRunUrl = (pipelineId: string) =>
  `${BASE_URL}/pipelines/${pipelineId}/run`

/**
 * Pipelines
 */

export const listPipelines = (): UseQueryOptions<Pipeline[], HTTPError> => ({
  queryKey: ['pipelines'],
  queryFn: async () => {
    const pipelines = await get<Pipeline[]>('pipelines/')

    pipelines.forEach((pipeline) => {
      pipeline.triggers.forEach((trigger) => {
        if (trigger.next_fire_time) {
          trigger.next_fire_time = new Date(trigger.next_fire_time)
        }
      })
    })

    return pipelines.map(
      (pipeline) =>
        new Pipeline(
          pipeline.id,
          pipeline.name,
          pipeline.description,
          pipeline.tasks,
          pipeline.triggers,
          pipeline.is_uploaded,
          pipeline.pipeline_type,
          pipeline.active_run
        )
    )
  },
  initialData: [],
  refetchInterval: (query) => query.state.data?.some(p => p.pipeline_type === 'service') ? 5000 : false,
})

export const getPipeline = (
  pipelineId: string
): UseQueryOptions<Pipeline, HTTPError> => ({
  queryKey: ['pipeline', pipelineId],
  queryFn: async () => {
    const pipeline = await get<Pipeline>(`pipelines/${pipelineId}`)

    pipeline.triggers.forEach((trigger) => {
      if (trigger.next_fire_time) {
        trigger.next_fire_time = new Date(trigger.next_fire_time)
      }
    })

    return new Pipeline(
      pipeline.id,
      pipeline.name,
      pipeline.description,
      pipeline.tasks,
      pipeline.triggers,
      pipeline.is_uploaded,
      pipeline.pipeline_type,
      pipeline.active_run
    )
  },
  initialData: new Pipeline('', '', '', [], []),
  refetchInterval: (query) => query.state.data?.pipeline_type === 'service' ? 5000 : false,
  enabled: !!pipelineId,
})

export const getPipelineInputSchema = (
  pipelineId: string
): UseQueryOptions<JSONSchema7, HTTPError> => ({
  queryKey: ['pipeline-input', pipelineId],
  queryFn: async () => {
    return await get(`pipelines/${pipelineId}/input-schema`)
  },
})

/**
 * Runs
 */

export const listRuns = (
  pipelineId?: string,
  triggerId?: string
): UseQueryOptions<PipelineRun[], HTTPError> => ({
  queryKey: ['runs', pipelineId, triggerId],
  queryFn: async () => {
    const params = {
      pipeline_id: pipelineId ?? '',
      trigger_id: triggerId ?? '',
    }

    const runs = await get<any[]>('runs/', {
      searchParams: params,
    })

    runs.forEach((run) => {
      run.start_time = new Date(run.start_time)
      if (run.scheduled_for) run.scheduled_for = new Date(run.scheduled_for)
    })

    return runs as PipelineRun[]
  },
  initialData: [],
})

export const getRun = (
  pipelineId: string,
  triggerId: string,
  runId: number
): UseQueryOptions<PipelineRun, HTTPError> => ({
  queryKey: ['runs', pipelineId, triggerId, runId],
  queryFn: async () => {
    const run = await get(`runs/${runId}`)
    run.start_time = new Date(run.start_time)
    if (run.scheduled_for) run.scheduled_for = new Date(run.scheduled_for)

    return run as PipelineRun
  },
  enabled: !!(pipelineId && triggerId && runId),
})

export const getLogs = (
  runId: number
): UseQueryOptions<LogEntry[], HTTPError> => ({
  queryKey: ['logs', runId],
  queryFn: async () => {
    const rawLogs = await client.get(`runs/${runId}/logs`).text()

    if (!rawLogs) {
      return []
    }

    // Logs data is in JSONL format (1 JSON object per line). The file is
    // appended to while a run is in flight, so a fetch can race with a
    // partially-written last line; skip empty / unparseable lines instead of
    // failing the whole fetch (which would hide every log behind "加载日志出错").
    // The next refetch (triggered on run-update) picks up the complete line.
    const logs: LogEntry[] = []
    let nextId = 0
    for (const line of rawLogs.split('\n')) {
      const trimmed = line.trim()
      if (!trimmed) continue
      try {
        const parsed = JSON.parse(trimmed)
        parsed.id = nextId++
        parsed.timestamp = new Date(parsed.timestamp)
        logs.push(parsed)
      } catch {
        // partial / malformed line (e.g. concurrent write) — skip it
      }
    }
    return logs
  },
  enabled: !!runId,
  initialData: [],
})

export const getRunDataUrl = (runId: number, taskId: string) =>
  `runs/${runId}/data/${taskId}`

export const getRunData = (
  runId: number,
  taskId: string
): UseQueryOptions<any, HTTPError> => ({
  queryKey: ['getRunData', { runId, taskId }],
  queryFn: async () => {
    return await get(getRunDataUrl(runId, taskId))
  },
})

export const runPipeline = (
  pipelineId: string,
  triggerId?: string
): UseMutationOptions<
  PipelineRun,
  PlomberyHttpError,
  Record<string, any> | void
> => ({
  async mutationFn(params) {
    return await post<PipelineRun>(`pipelines/${pipelineId}/run`, {
      json: {
        trigger_id: triggerId,
        params,
        reason: 'web',
      },
    })
  },
})

export const stopRun = (
  runId: number
): UseMutationOptions<PipelineRun, PlomberyHttpError, void> => ({
  async mutationFn() {
    return await post<PipelineRun>(`runs/${runId}/stop`)
  },
})

export const clearRuns = (): UseMutationOptions<
  { deleted: number },
  PlomberyHttpError,
  void
> => ({
  async mutationFn() {
    try {
      return await client.delete('runs/').json<{ deleted: number }>()
    } catch (e) {
      const error = e as HTTPError
      let data: any
      try {
        data = await error.response.json()
      } catch {
        data = undefined
      }
      throw new PlomberyHttpError(
        data?.detail || `Clear runs failed (HTTP ${error.response.status})`,
        error.response.status,
        data
      )
    }
  },
})

/**
 * Create a new (initially empty) pipeline. Stages are uploaded afterwards.
 */
export const createPipeline = (): UseMutationOptions<
  any,
  PlomberyHttpError,
  { id: string; name?: string; description?: string; pipeline_type?: PipelineType }
> => ({
  async mutationFn(body) {
    return await post('pipelines/', { json: body })
  },
})

/**
 * Rename / re-describe a pipeline.
 */
export const updatePipeline = (
  pipelineId: string
): UseMutationOptions<any, PlomberyHttpError, { name?: string; description?: string; pipeline_type?: PipelineType }> => ({
  async mutationFn(body) {
    return await patch(`pipelines/${pipelineId}`, { json: body })
  },
})

export const deletePipeline = (): UseMutationOptions<
  void,
  PlomberyHttpError,
  string
> => ({
  async mutationFn(pipelineId) {
    try {
      await client.delete(`pipelines/${pipelineId}`)
    } catch (e) {
      const error = e as HTTPError
      let data: any
      try {
        data = await error.response.json()
      } catch {
        data = undefined
      }
      throw new PlomberyHttpError(
        data?.detail || `Delete failed (HTTP ${error.response.status})`,
        error.response.status,
        data
      )
    }
  },
})

/**
 * Stages (uploaded @task scripts).
 */

export const listStages = (
  pipelineId: string
): UseQueryOptions<Stage[], HTTPError> => ({
  queryKey: ['stages', pipelineId],
  queryFn: async () => await get<Stage[]>(`pipelines/${pipelineId}/stages`),
  enabled: !!pipelineId,
})

/** Upload a stage script (FormData; handles non-JSON errors like HTTP 413). */
export const uploadStage = (
  pipelineId: string
): UseMutationOptions<Stage, Error, { file: File; note?: string }> => ({
  async mutationFn({ file, note }) {
    const formData = new FormData()
    formData.append('file', file)
    if (note) formData.append('note', note)
    try {
      // 上传接口会同步安装缺失依赖，单个包的安装最多等待五分钟。
      return await client
        .post(`pipelines/${pipelineId}/stages`, { body: formData, timeout: 360_000 })
        .json<Stage>()
    } catch (error) {
      if (error instanceof TimeoutError) {
        throw new Error('上传等待超时，请刷新阶段列表确认脚本是否已保存。', { cause: error })
      }
      if (!(error instanceof HTTPError)) throw error

      const { response } = error
      const raw = await response.text().catch(() => '')
      let data
      try {
        data = JSON.parse(raw)
      } catch {
        data = { detail: raw }
      }
      const detail = data?.detail
      throw new PlomberyHttpError(
        (typeof detail === 'string' ? detail : JSON.stringify(detail)) ||
          `上传失败（HTTP ${response.status}）`,
        response.status,
        data
      )
    }
  },
})

export const updateStage = (
  pipelineId: string
): UseMutationOptions<Stage, PlomberyHttpError, { stageId: number; note?: string }> => ({
  async mutationFn({ stageId, note }) {
    return await patch(`pipelines/${pipelineId}/stages/${stageId}`, { json: { note } })
  },
})

export const deleteStage = (
  pipelineId: string
): UseMutationOptions<void, PlomberyHttpError, number> => ({
  async mutationFn(stageId) {
    await del(`pipelines/${pipelineId}/stages/${stageId}`)
  },
})

/** Reorder stages; the server returns the reordered list. `order` = stage ids. */
export const reorderStages = (
  pipelineId: string
): UseMutationOptions<Stage[], PlomberyHttpError, number[]> => ({
  async mutationFn(order) {
    return await post<Stage[]>(`pipelines/${pipelineId}/stages/reorder`, {
      json: { order },
    })
  },
})

export const getLatestRelease = (): UseQueryOptions<{
  tag_name: string
  prerelease: boolean
}> => ({
  queryKey: ['gh', 'latest-release'],
  queryFn: async () => {
    return await ky
      .get(
        'https://api.github.com/repos/lucafaggianelli/plombery/releases/latest'
      )
      .json<{ tag_name: string; prerelease: boolean }>()
  },
})

/**
 * Schedules
 */

export const listSchedules = (
  pipelineId: string
): UseQueryOptions<PipelineSchedule[], HTTPError> => ({
  queryKey: ['schedules', pipelineId],
  queryFn: async () => {
    const data = await get<any[]>(`pipelines/${pipelineId}/schedules`)
    return data.map((s) => ({
      ...s,
      next_fire_time: s.next_fire_time ? new Date(s.next_fire_time) : null,
    }))
  },
  enabled: !!pipelineId,
})

export const createSchedule = (
  pipelineId: string
): UseMutationOptions<PipelineSchedule, PlomberyHttpError, any> => ({
  async mutationFn(body) {
    return await post<PipelineSchedule>(`pipelines/${pipelineId}/schedules`, {
      json: body,
    })
  },
})

export const updateSchedule = (
  pipelineId: string,
  triggerId: string
): UseMutationOptions<PipelineSchedule, PlomberyHttpError, any> => ({
  async mutationFn(body) {
    return await patch<PipelineSchedule>(
      `pipelines/${pipelineId}/schedules/${triggerId}`,
      { json: body }
    )
  },
})

export const deleteSchedule = (
  pipelineId: string,
  triggerId: string
): UseMutationOptions<void, PlomberyHttpError, void> => ({
  async mutationFn() {
    await del(`pipelines/${pipelineId}/schedules/${triggerId}`)
  },
})

export const deleteScheduleById = (
  pipelineId: string
): UseMutationOptions<void, PlomberyHttpError, string> => ({
  // triggerId is the mutation arg (so one hook can delete any row)
  async mutationFn(triggerId) {
    await del(`pipelines/${pipelineId}/schedules/${triggerId}`)
  },
})

/**
 * Task timing
 */

export const getTaskTiming = (
  pipelineId: string
): UseQueryOptions<TaskTimingItem[], HTTPError> => ({
  queryKey: ['task-timing', pipelineId],
  queryFn: async () => await get<TaskTimingItem[]>(`pipelines/${pipelineId}/task-timing`),
  enabled: !!pipelineId,
})

export const saveTaskTiming = (
  pipelineId: string
): UseMutationOptions<any, PlomberyHttpError, TaskTimingItem[]> => ({
  async mutationFn(items) {
    return await put(`pipelines/${pipelineId}/task-timing`, { json: { items } })
  },
})
