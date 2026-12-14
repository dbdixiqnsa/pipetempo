import { PlusIcon } from '@heroicons/react/24/outline'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router'

import { createPipeline, listPipelines } from '@/repository'
import Dialog from './Dialog'
import PipelineTypeField from './PipelineTypeField'
import type { PipelineType } from '@/types'

/** Lowercase-ASCII slug for an id; non-ASCII (e.g. Chinese) collapses to '_'
 * then is trimmed, so empty names / Chinese names fall back to 'pipeline'. */
function slugify(s: string): string {
  return s
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9_-]+/g, '_')
    .replace(/^_+|_+$/g, '')
    .slice(0, 40)
}

/** Auto-generate a unique pipeline id from the name, appending _2, _3, ... until
 * it does not collide with an existing pipeline id. */
function generateId(name: string, existing: Set<string>): string {
  const base = slugify(name) || 'pipeline'
  if (!existing.has(base)) return base
  let n = 2
  while (existing.has(`${base}_${n}`)) n += 1
  return `${base}_${n}`
}

const CreatePipelineDialog: React.FC = () => {
  const [open, setOpen] = useState(false)
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [pipelineType, setPipelineType] = useState<PipelineType>('script')
  const queryClient = useQueryClient()
  const navigate = useNavigate()

  // Existing ids so the generated id is unique on the client (the backend still
  // enforces uniqueness as a final guard).
  const pipelinesQuery = useQuery(listPipelines())
  const existingIds = useMemo(
    () => new Set((pipelinesQuery.data ?? []).map((p) => p.id)),
    [pipelinesQuery.data]
  )
  const id = useMemo(() => generateId(name, existingIds), [name, existingIds])

  const mutation = useMutation({
    ...createPipeline(),
    onSuccess: async (pipeline: any) => {
      await queryClient.invalidateQueries({ queryKey: ['pipelines'] })
      setName('')
      setDescription('')
      setPipelineType('script')
      setOpen(false)
      navigate(`/pipelines/${pipeline.id}`)
    },
  })

  const errorMsg = mutation.error?.message

  return (
    <>
      <Button size="sm" onClick={() => setOpen(true)}>
        <PlusIcon className="h-4 w-4" />
        创建流水线
      </Button>

      <Dialog
        isOpen={open}
        title="创建流水线"
        subtitle="新建一条空流水线，随后在其中上传多个 Python 脚本作为阶段。"
        onClose={() => {
          if (!mutation.isPending) setOpen(false)
        }}
      >
        <form
          onSubmit={(event) => {
            event.preventDefault()
            mutation.mutate({
              id,
              pipeline_type: pipelineType,
              name: name.trim() || undefined,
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
                onChange={(e: React.ChangeEvent<HTMLInputElement>) =>
                  setName(e.target.value)
                }
                style={{ marginTop: 4 }}
              />
            </div>

            <div>
              <span className="text-sm">描述</span>
              <Textarea
                value={description}
                placeholder="（可选）这条流水线做什么"
                onChange={(e: React.ChangeEvent<HTMLTextAreaElement>) =>
                  setDescription(e.target.value)
                }
                style={{ marginTop: 4 }}
              />
            </div>

            {errorMsg && (
              <span className="text-sm text-danger">{errorMsg}</span>
            )}
          </div>

          <div className="mt-6 flex justify-end gap-4">
            <Button
              type="button"
              variant="outline"
              onClick={() => setOpen(false)}
              disabled={mutation.isPending}
            >
              取消
            </Button>
            <Button type="submit" disabled={mutation.isPending}>
              {mutation.isPending ? '创建中…' : '创建'}
            </Button>
          </div>
        </form>
      </Dialog>
    </>
  )
}

export default CreatePipelineDialog
