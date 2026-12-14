import { PlayIcon } from '@heroicons/react/24/outline'
import { useMutation, useQuery } from '@tanstack/react-query'
import { Button } from '@/components/ui/button'
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router'

import { getPipelineInputSchema, getTaskTiming, runPipeline } from '../repository'
import { Pipeline } from '../types'
import Dialog from './Dialog'
import JsonSchemaForm from './JsonSchemaForm'

interface Props {
  pipeline: Pipeline | null
  /** When provided, the dialog is controlled (parent manages open state) and
   *  NO trigger button is rendered. When omitted, the dialog is uncontrolled
   *  with an internal trigger button — legacy `<ManualRunDialog pipeline={p} />`
   *  callers keep working unchanged. */
  open?: boolean
  onOpenChange?: (o: boolean) => void
}

const ManualRunDialog: React.FC<Props> = ({ pipeline, open, onOpenChange }) => {
  const controlled = open !== undefined
  const [internalOpen, setInternalOpen] = useState(false)
  const isOpen = controlled ? (open as boolean) : internalOpen
  const navigate = useNavigate()

  const setOpen = (next: boolean) => {
    if (!controlled) setInternalOpen(next)
    onOpenChange?.(next)
  }

  // Reset internal open if the pipeline changes (defensive; controlled callers
  // manage their own state).
  useEffect(() => {
    if (!controlled && !pipeline) setInternalOpen(false)
  }, [controlled, pipeline])

  const pipelineId = pipeline?.id ?? ''

  const query = useQuery({
    ...getPipelineInputSchema(pipelineId),
    enabled: isOpen && !!pipeline,
  })

  const timingQuery = useQuery({
    ...getTaskTiming(pipelineId),
    enabled: isOpen && !!pipeline,
  })
  const hasFutureGate = (timingQuery.data ?? []).some(
    (t) => t.start_at && new Date(t.start_at).getTime() > Date.now()
  )

  const runPipelineMutation = useMutation(runPipeline(pipelineId))

  const formErrors =
    runPipelineMutation.isError && runPipelineMutation.error.status === 422
      ? Object.fromEntries(
          runPipelineMutation.error.data.data.detail.map((detail: any) => [
            detail.loc.join('.'),
            detail.msg,
          ])
        )
      : undefined

  const detail = runPipelineMutation.error?.data?.data?.detail
  const genericError = typeof detail === 'string' ? detail : runPipelineMutation.error?.message

  return (
    <>
      {/* Uncontrolled mode renders the trigger; controlled mode renders none. */}
      {!controlled && (
        <Button variant="outline" size="sm" onClick={() => setOpen(true)}>
          <PlayIcon className="h-4 w-4" />
          运行
        </Button>
      )}

      <Dialog
        isOpen={isOpen}
        title={pipeline ? `手动运行 ${pipeline.name}` : '手动运行'}
        onClose={() => setOpen(false)}
      >
        <form
          onSubmit={async (event) => {
            event.preventDefault()

            const params = Object.fromEntries(
              new FormData(event.target as HTMLFormElement).entries()
            )

            try {
              const data = await runPipelineMutation.mutateAsync(params)
              navigate(
                `/pipelines/${data.pipeline_id}/triggers/${data.trigger_id}/runs/${data.id}`
              )
              setOpen(false)
            } catch (error) {
              console.error(error)
            }
          }}
        >
          {query.isPending || query.isFetching ? (
            '加载中…'
          ) : query.isError ? (
            '错误'
          ) : (
            <div style={{ width: 350 }}>
              <JsonSchemaForm schema={query.data} errors={formErrors} />

              {hasFutureGate && (
                <span className="mt-2 block text-sm text-warning">
                  本流水线含任务时间门,手动运行可能长时间挂起。
                </span>
              )}

              {genericError && (
                <span className="mt-2 block text-sm text-danger">
                  {genericError}
                </span>
              )}
            </div>
          )}

          <div className="mt-6 flex justify-end gap-4">
            <Button
              type="button"
              variant="outline"
              onClick={() => {
                setOpen(false)
              }}
              disabled={runPipelineMutation.isPending}
            >
              关闭
            </Button>

            <Button
              type="submit"
              disabled={runPipelineMutation.isPending}
            >
              <PlayIcon className="h-4 w-4" />
              运行
            </Button>
          </div>
        </form>
      </Dialog>
    </>
  )
}

export default ManualRunDialog
