import { Button } from '@/components/ui/button'
import { useState } from 'react'

import { LogEntry } from '@/types'
import Dialog from './Dialog'

interface Props {
  logEntry: LogEntry
}

const TracebackInfoDialog: React.FC<Props> = ({ logEntry }) => {
  const [open, setOpen] = useState(false)

  return (
    <div className="mt-1 flex">
      <Button variant="link" size="sm" onClick={() => setOpen(true)}>
        异常追踪信息
      </Button>

      <Dialog
        isOpen={open}
        title="异常追踪信息"
        footer={
          <Button
            variant="default"
            onClick={() => {
              setOpen(false)
            }}
          >
            关闭
          </Button>
        }
        onClose={() => setOpen(false)}
      >
        <pre className="max-h-80 overflow-auto rounded-md bg-muted p-3 text-xs font-mono">
          {logEntry.exc_info}
        </pre>
      </Dialog>
    </div>
  )
}

export default TracebackInfoDialog
