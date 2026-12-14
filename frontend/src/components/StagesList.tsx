import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowPathIcon, ArrowUpTrayIcon, ChevronDownIcon, TrashIcon } from '@heroicons/react/24/outline'
import { Bars3Icon } from '@heroicons/react/24/solid'
import React, { useEffect, useMemo, useRef, useState } from 'react'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import {
  deleteStage,
  getTaskTiming,
  reorderStages,
  saveTaskTiming,
  updateStage,
  uploadStage,
  listStages,
} from '@/repository'
import { Pipeline, Stage, TaskTimingItem } from '@/types'
import { isoToLocalInput, localInputToIso } from '@/utils/datetime'
import DateTimeField from '@/components/ui/date-time-field'
import Dialog from './Dialog'

interface Props {
  pipeline: Pipeline
}

const StagesList: React.FC<Props> = ({ pipeline }) => {
  const qc = useQueryClient()
  const stagesQuery = useQuery({ ...listStages(pipeline.id), enabled: !!pipeline.id })
  const timingQuery = useQuery({ ...getTaskTiming(pipeline.id), enabled: !!pipeline.id })
  // Memoize so the array identity is stable across renders (the draft-seeding
  // effect depends on it; a fresh [] every render would re-run it constantly).
  const stages = useMemo(() => stagesQuery.data ?? [], [stagesQuery.data])

  // timing draft: task_id -> { delay_seconds, start_at }
  const [draft, setDraft] = useState<Record<string, TaskTimingItem>>({})
  const [dragId, setDragId] = useState<number | null>(null)
  const [note, setNote] = useState('')
  const [toDelete, setToDelete] = useState<Stage | null>(null)
  const [justSaved, setJustSaved] = useState(false)
  const fileInputRef = useRef<HTMLInputElement>(null)
  const savedTimer = useRef<number | null>(null)

  useEffect(() => {
    // Merge, don't overwrite: preserve any in-progress user edits (existing
    // entries), seed defaults for newly-added stages, and drop removed stages.
    // This prevents a sibling refetch (note save / upload / reorder / delete)
    // from wiping unsaved timing edits.
    const byTask = new Map((timingQuery.data ?? []).map((t) => [t.task_id, t]))
    setDraft((prev) => {
      // Rebuild only from current stages (removed ones drop out automatically),
      // preserving any in-progress edits for stages that remain.
      const next: Record<string, TaskTimingItem> = {}
      for (const s of stages) {
        next[s.task_id] =
          prev[s.task_id] ??
          byTask.get(s.task_id) ?? {
            task_id: s.task_id,
            delay_seconds: null,
            start_at: null,
            enabled: true,
          }
      }
      return next
    })
  }, [stages, timingQuery.data])

  const uploadMutation = useMutation({
    ...uploadStage(pipeline.id),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ['stages', pipeline.id] })
      await qc.invalidateQueries({ queryKey: ['pipeline', pipeline.id] })
      setNote('')
      if (fileInputRef.current) fileInputRef.current.value = ''
    },
  })
  const deleteMutation = useMutation({
    ...deleteStage(pipeline.id),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ['stages', pipeline.id] })
      await qc.invalidateQueries({ queryKey: ['pipeline', pipeline.id] })
    },
  })
  const reorderMutation = useMutation({
    ...reorderStages(pipeline.id),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ['stages', pipeline.id] })
      await qc.invalidateQueries({ queryKey: ['pipeline', pipeline.id] })
    },
  })
  const noteMutation = useMutation({
    ...updateStage(pipeline.id),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ['stages', pipeline.id] })
      await qc.invalidateQueries({ queryKey: ['pipeline', pipeline.id] })
    },
  })
  const timingMutation = useMutation({
    ...saveTaskTiming(pipeline.id),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ['task-timing', pipeline.id] })
      setJustSaved(true)
      if (savedTimer.current) window.clearTimeout(savedTimer.current)
      savedTimer.current = window.setTimeout(() => setJustSaved(false), 2500)
    },
  })

  const updateTiming = (taskId: string, patch: Partial<TaskTimingItem>) =>
    setDraft((d) => ({ ...d, [taskId]: { ...d[taskId], ...patch } }))

  // Clear one stage's delay and start_at (draft only; persist via 保存时序).
  const clearTiming = (taskId: string) =>
    setDraft((d) =>
      d[taskId]
        ? { ...d, [taskId]: { ...d[taskId], delay_seconds: null, start_at: null } }
        : d
    )

  const onFilePicked = (file?: File) => {
    if (!file) return
    uploadMutation.mutate({ file, note: note.trim() || undefined })
  }

  const handleDrop = (targetId: number) => {
    if (dragId === null || dragId === targetId) {
      setDragId(null)
      return
    }
    const ids = stages.map((s) => s.id)
    const from = ids.indexOf(dragId)
    const to = ids.indexOf(targetId)
    setDragId(null)
    if (from < 0 || to < 0) return
    ids.splice(to, 0, ids.splice(from, 1)[0])
    reorderMutation.mutate(ids)
  }

  const saveTiming = () => {
    timingMutation.mutate(stages.map((s) => draft[s.task_id]))
  }

  const saveNote = (stage: Stage, value: string) => {
    noteMutation.mutate({ stageId: stage.id, note: value })
  }

  // Client-side mirror of the backend ordering rule: along execution order,
  // a stage's start_at must not be earlier than the most recent prior stage
  // that has a start_at. Produces an inline message per offending stage so the
  // user is told the moment they pick a bad time (not only on save).
  const { startAtErrors, hasOrderError } = useMemo(() => {
    const errs: Record<string, string | null> = {}
    let lastIdx = -1 // index of the most recent prior stage that has a start_at
    for (let i = 0; i < stages.length; i++) {
      const cur = draft[stages[i].task_id]?.start_at
      if (!cur) continue
      if (lastIdx >= 0) {
        const prev = draft[stages[lastIdx].task_id]?.start_at
        if (prev && new Date(cur).getTime() < new Date(prev).getTime()) {
          errs[stages[i].task_id] = `开始时刻不能早于第 ${lastIdx + 1} 阶段`
        }
      }
      lastIdx = i
    }
    return { startAtErrors: errs, hasOrderError: Object.values(errs).some(Boolean) }
  }, [stages, draft])

  return (
    <Card className="p-0 overflow-visible">
      <h3 className="p-6 pb-2 text-base font-semibold leading-none tracking-tight">阶段脚本</h3>
      <p className="px-6 pb-4 text-sm text-muted-foreground">
        {pipeline.pipeline_type === 'service' && '将持续监听的服务入口放在最后一个阶段。手动启动服务时会跳过阶段等待。'}
        按从上到下的顺序执行。可拖动行首手柄调整顺序。每个阶段可设置「延迟(秒)」或「开始时刻(ISO，带时区)」；若设置了开始时刻，则严格按该时刻运行（忽略延迟）。
        重新上传<b>同名脚本</b>会原地替换对应阶段（阶段顺序、备注与时序保留），不会新增阶段。
      </p>

      {stages.length === 0 ? (
        <div className="px-6 pb-6">
          <span className="italic text-sm text-muted-foreground">该流水线还没有阶段脚本。上传一个 Python 脚本（定义一个 @task）作为第一个阶段。</span>
        </div>
      ) : (
        <div className="px-6 pb-2 flex flex-col gap-3">
          {stages.map((stage, i) => {
            const t = draft[stage.task_id]
            const isDragging = dragId === stage.id
            return (
              <React.Fragment key={stage.id}>
              <div
                onDragOver={(e) => e.preventDefault()}
                onDrop={(e) => {
                  e.preventDefault()
                  handleDrop(stage.id)
                }}
                className={`rounded-lg border border-border p-3 transition-shadow hover:shadow-soft ${
                  isDragging ? 'opacity-50' : ''
                } ${stage.status === 'error' ? 'border-danger' : ''}`}
              >
                {/* Header: identity (left) + actions (right) */}
                <div className="flex justify-between items-center gap-2">
                  <div className="flex justify-start items-center gap-2 min-w-0">
                    {/* Only the handle is draggable so typing in the inputs below
                        doesn't start a card drag. */}
                    <span
                      draggable
                      onDragStart={() => setDragId(stage.id)}
                      onDragEnd={() => setDragId(null)}
                      className="cursor-grab active:cursor-grabbing text-muted-foreground"
                      title="拖动调整顺序"
                    >
                      <Bars3Icon className="h-4 w-4 cursor-grab text-muted-foreground" />
                    </span>
                    <Badge variant="default">
                      #{i + 1}
                    </Badge>
                    <div className="min-w-0">
                      <span className="truncate block text-sm text-foreground">
                        <span className="font-semibold">{stage.task_name}</span>
                      </span>
                      <span
                        className="truncate block text-xs text-muted-foreground"
                        title={stage.original_filename}
                      >
                        {stage.original_filename}
                      </span>
                    </div>
                  </div>

                  <div className="flex justify-end items-center gap-2 shrink-0">
                    {stage.status === 'error' && (
                      <Badge variant="destructive" title={stage.last_error ?? ''}>
                        加载失败
                      </Badge>
                    )}
                    <Button
                      variant="ghost"
                      size="icon"
                      disabled={deleteMutation.isPending}
                      onClick={() => setToDelete(stage)}
                    >
                      <TrashIcon className="h-4 w-4" />
                    </Button>
                  </div>
                </div>

                {/* Config: note / delay / start_at on a responsive grid so they
                    don't crush together. Note is widest; delay narrowest. */}
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-[1.6fr_1fr_1.4fr] gap-3 mt-3">
                  <div className="flex flex-col min-w-0">
                    <span className="text-xs text-muted-foreground">备注</span>
                    <Input
                      placeholder="（可选）"
                      defaultValue={stage.note ?? ''}
                      onBlur={(e) => {
                        if (e.target.value !== (stage.note ?? '')) {
                          saveNote(stage, e.target.value)
                        }
                      }}
                    />
                  </div>

                  <div className="flex flex-col min-w-0">
                    <span className="text-xs text-muted-foreground">延迟(秒)</span>
                    <Input
                      type="number"
                      min="0"
                      value={t?.delay_seconds == null ? '' : String(t.delay_seconds)}
                      onChange={(e) => {
                        const raw = e.target.value
                        if (raw === '') {
                          updateTiming(stage.task_id, { delay_seconds: null })
                          return
                        }
                        const n = Number(raw)
                        updateTiming(stage.task_id, {
                          delay_seconds: Number.isNaN(n) ? null : n,
                        })
                      }}
                    />
                  </div>

                  <div className="flex flex-col min-w-0 sm:col-span-2 lg:col-span-1">
                    <span className="text-xs text-muted-foreground">开始时刻</span>
                    <div className="flex items-center gap-1.5">
                      <DateTimeField
                        className="flex-1"
                        value={isoToLocalInput(t?.start_at)}
                        onChange={(v) =>
                          updateTiming(stage.task_id, {
                            start_at: v ? localInputToIso(v) : null,
                          })
                        }
                      />
                      <Button
                        variant="outline"
                        size="sm"
                        title="清除延迟与开始时刻"
                        disabled={t?.delay_seconds == null && t?.start_at == null}
                        onClick={() => clearTiming(stage.task_id)}
                      >
                        清除
                      </Button>
                    </div>
                    {startAtErrors[stage.task_id] && (
                      <span className="text-sm text-danger mt-1">
                        {startAtErrors[stage.task_id]}
                      </span>
                    )}
                  </div>
                </div>
              </div>
              {i < stages.length - 1 && (
                <div className="flex justify-center -my-1 text-muted-foreground">
                  <ChevronDownIcon className="h-4 w-4" />
                </div>
              )}
              </React.Fragment>
            )
          })}
        </div>
      )}

      {/* Upload new stage + save timing */}
      <div className="border-t border-border p-4 mt-2">
        <div className="flex justify-between items-center flex-wrap gap-3">
          <div className="flex justify-start items-center gap-2">
            <Input
              placeholder="新阶段备注（可选）"
              value={note}
              onChange={(e) => setNote(e.target.value)}
              style={{ width: 220 }}
            />
            <input
              ref={fileInputRef}
              type="file"
              accept=".py"
              className="hidden"
              onChange={(e) => onFilePicked(e.target.files?.[0])}
            />
            <Button
              variant="outline"
              size="sm"
              onClick={() => fileInputRef.current?.click()}
              disabled={uploadMutation.isPending}
            >
              {uploadMutation.isPending && <ArrowPathIcon className="mr-2 h-4 w-4 animate-spin" />}
              <ArrowUpTrayIcon className="h-4 w-4" />
              上传脚本
            </Button>
            {uploadMutation.error?.message && (
              <span className="text-sm text-danger ml-2">
                {uploadMutation.error.message}
              </span>
            )}
          </div>

          <div className="flex justify-end items-center gap-2">
            {justSaved && (
              <span className="text-sm text-success">✓ 已保存</span>
            )}
            <Button
              onClick={saveTiming}
              disabled={timingMutation.isPending || stages.length === 0 || hasOrderError}
            >
              {timingMutation.isPending && <ArrowPathIcon className="mr-2 h-4 w-4 animate-spin" />}
              保存时序
            </Button>
          </div>
        </div>
        {hasOrderError && (
          <span className="text-sm text-warning mt-2">
            存在阶段开始时刻顺序冲突（后方阶段早于前方），已禁用保存，请先修正标红的阶段。
          </span>
        )}
        {timingMutation.error?.message && (
          <span className="text-sm text-danger mt-2">
            {timingMutation.error.message}
          </span>
        )}
        {(deleteMutation.error?.message ||
          reorderMutation.error?.message ||
          noteMutation.error?.message) && (
          <span className="text-sm text-danger mt-2">
            {deleteMutation.error?.message ??
              reorderMutation.error?.message ??
              noteMutation.error?.message}
          </span>
        )}
      </div>

      <Dialog
        isOpen={!!toDelete}
        title={`删除阶段 ${toDelete?.task_name ?? ''}`}
        onClose={() => setToDelete(null)}
      >
        <div style={{ width: 350 }}>
          <span className="text-sm text-foreground">
            确定删除该阶段脚本？此操作会移除其文件与运行数据，且不可撤销。流水线会按剩余阶段重建。
          </span>
          {deleteMutation.error?.message && (
            <span className="text-sm text-danger mt-2 block">
              {deleteMutation.error.message}
            </span>
          )}
        </div>
        <div className="flex justify-end space-x-6 mt-6">
          <Button
            type="button"
            variant="outline"
            onClick={() => setToDelete(null)}
            disabled={deleteMutation.isPending}
          >
            取消
          </Button>
          <Button
            variant="destructive"
            disabled={deleteMutation.isPending}
            onClick={async () => {
              if (!toDelete) return
              try {
                await deleteMutation.mutateAsync(toDelete.id)
                setToDelete(null)
              } catch (error) {
                console.error(error)
              }
            }}
          >
            <TrashIcon className="h-4 w-4" />
            {deleteMutation.isPending ? '删除中…' : '删除'}
          </Button>
        </div>
      </Dialog>
    </Card>
  )
}

export default StagesList
