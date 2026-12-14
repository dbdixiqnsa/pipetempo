import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useState } from 'react'

import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { listPipelines, updatePipeline } from '@/repository'
import type { Pipeline, PipelineType } from '@/types'
import PipelineTypeField from './PipelineTypeField'
import { toast } from 'sonner'
import Dialog from './Dialog'

const EditPipelineDialog: React.FC<{
  pipeline: Pipeline | null
  open: boolean
  onOpenChange: (open: boolean) => void
}> = ({ pipeline, open, onOpenChange }) => {
  const queryClient = useQueryClient()
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [pipelineType, setPipelineType] = useState<PipelineType>('script')

  const pipelinesQuery = useQuery(listPipelines())
  // Names of OTHER pipelines, for a client-side duplicate check (backend 409 is the guard).
  const otherNames = useMemo(
    () =>
      new Set(
        (pipelinesQuery.data ?? [])
          .filter((p) => p.id !== pipeline?.id)
          .map((p) => p.name)
      ),
    [pipelinesQuery.data, pipeline?.id]
  )

  useEffect(() => {
    if (open && pipeline) {
      setName(pipeline.name ?? '')
      setDescription(pipeline.description ?? '')
      setPipelineType(pipeline.pipeline_type)
    }
  }, [open, pipeline])

  const mutation = useMutation({
    ...updatePipeline(pipeline?.id ?? ''),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['pipelines'] })
      await queryClient.invalidateQueries({ queryKey: ['pipeline', pipeline?.id] })
      onOpenChange(false)
      toast.success('修改成功')
    },
  })

  if (!open || !pipeline) return null

  const trimmedName = name.trim()
  const currentName = pipeline.name ?? ''
  const nameUnchanged = trimmedName === currentName
  const nameDuplicate = !nameUnchanged && trimmedName !== '' && otherNames.has(trimmedName)
  const nameEmpty = trimmedName === ''
  const descriptionChanged = description.trim() !== (pipeline.description ?? '')
  const canSubmit =
    !mutation.isPending &&
    !nameEmpty &&
    !nameDuplicate &&
    (!nameUnchanged || descriptionChanged || pipelineType !== pipeline.pipeline_type)

  const backendDetail = (mutation.error as any)?.data?.data?.detail
  const errorMsg = nameDuplicate
    ? '该名称已被其它流水线使用'
    : backendDetail ?? mutation.error?.message

  return (
    <Dialog
      isOpen={open}
      title={`编辑 ${pipeline.name ?? ''}`}
      subtitle="流水线空闲时可以更改类型。"
      onClose={() => {
        if (!mutation.isPending) onOpenChange(false)
      }}
    >
      <form
        onSubmit={(event) => {
          event.preventDefault()
          if (!canSubmit) return
          mutation.mutate({
            name: trimmedName || undefined,
            pipeline_type: pipelineType,
            description: description.trim() || undefined,
          })
        }}
      >
        <div className="flex flex-col gap-4" style={{ width: 380 }}>
          <PipelineTypeField value={pipelineType} onChange={setPipelineType} />
          <div>
            <span className="text-sm">名称</span>
            <Input
              value={name}
              placeholder="我的流水线"
              onChange={(e: React.ChangeEvent<HTMLInputElement>) => setName(e.target.value)}
              style={{ marginTop: 4 }}
            />
          </div>

          <div>
            <span className="text-sm">描述</span>
            <Textarea
              value={description}
              placeholder="（可选）这条流水线做什么"
              onChange={(e: React.ChangeEvent<HTMLTextAreaElement>) => setDescription(e.target.value)}
              style={{ marginTop: 4 }}
            />
          </div>

          {errorMsg && <span className="text-sm text-danger">{errorMsg}</span>}
        </div>

        <div className="mt-6 flex justify-end gap-4">
          <Button type="button" variant="outline" onClick={() => onOpenChange(false)} disabled={mutation.isPending}>
            取消
          </Button>
          <Button type="submit" disabled={!canSubmit}>
            {mutation.isPending ? '保存中…' : '保存'}
          </Button>
        </div>
      </form>
    </Dialog>
  )
}

export default EditPipelineDialog
