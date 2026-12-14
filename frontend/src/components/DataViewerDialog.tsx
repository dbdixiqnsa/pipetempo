import React, { Suspense } from 'react'
import { Button } from '@/components/ui/button'
import { useQuery } from '@tanstack/react-query'
import { ArrowDownTrayIcon } from '@heroicons/react/24/outline'

import { getApiUrl, getRunData, getRunDataUrl } from '@/repository'
import Dialog from './Dialog'

interface Props {
  runId: number
  taskId: string
  open: boolean
  onClose: () => any
}

const HotTable = React.lazy(() => import('./HandsonTable.js'))
const ReactJson = React.lazy(() => import('@microlink/react-json-view'))

const JsonComponent: React.FC<{ data: any }> = ({ data }) => {
  const isDark = document.documentElement.classList.contains('dark')

  return (
    <div className="border dark:border-slate-800 rounded-lg">
      <Suspense fallback={<div>加载表格组件中…</div>}>
        <ReactJson
          src={data}
          collapseStringsAfterLength={50}
          iconStyle="triangle"
          theme={isDark ? 'summerfruit' : 'summerfruit:inverted'}
          style={{
            padding: 24,
            borderRadius: 'inherit',
          }}
        />
      </Suspense>
    </div>
  )
}

const PrimitiveComponent: React.FC<{ data: any }> = ({ data }) => {
  return (
    <div className="border dark:border-slate-800 rounded-lg p-6">
      {JSON.stringify(data)}
    </div>
  )
}

const DataViewer: React.FC<{ data: any }> = ({ data }) => {
  if (Array.isArray(data) && typeof data[0] === 'object') {
    return (
      <Suspense fallback={<div>加载表格组件中…</div>}>
        <HotTable
          data={data}
          rowHeaders={true}
          colHeaders={Object.keys(data[0])}
          height="70vh"
          width="700px"
          licenseKey="non-commercial-and-evaluation"
        />
      </Suspense>
    )
  } else if (typeof data === 'object' && data !== null) {
    return <JsonComponent data={data} />
  } else {
    return <PrimitiveComponent data={data} />
  }
}

const DataViewerDialog: React.FC<Props> = ({
  runId,
  taskId,
  open,
  onClose,
}) => {
  const query = useQuery({
    ...getRunData(runId, taskId),
    enabled: open,
  })

  return (
    <>
      <Dialog
        title={taskId}
        subtitle="查看数据"
        isOpen={open}
        footer={
          <>
            <Button variant="outline" onClick={() => onClose()}>
              关闭
            </Button>

            <Button asChild>
              <a
                href={`${getApiUrl()}/${getRunDataUrl(runId, taskId)}`}
                target="_blank"
                rel="noopener noreferrer"
              >
                <ArrowDownTrayIcon className="h-4 w-4" />
                下载
              </a>
            </Button>
          </>
        }
        onClose={onClose}
      >
        {query.isPending && <div>加载中…</div>}

        {query.isError &&
          (query.error.response.status === 404 ? (
            <span className="text-sm text-foreground">该任务没有数据</span>
          ) : (
            <span className="text-sm text-danger">
              获取任务数据出错:{query.error.message}
            </span>
          ))}

        {!query.isPending && !query.isError && <DataViewer data={query.data} />}
      </Dialog>
    </>
  )
}

export default DataViewerDialog
