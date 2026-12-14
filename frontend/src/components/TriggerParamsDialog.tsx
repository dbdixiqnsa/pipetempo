import { WrenchScrewdriverIcon } from '@heroicons/react/24/outline'
import { Button } from '@/components/ui/button'
import { useState } from 'react'

import { Trigger } from '@/types'
import Dialog from './Dialog'

interface Props {
  trigger: Trigger
}

const TriggerParamsDialog: React.FC<Props> = ({ trigger }) => {
  const [open, setOpen] = useState(false)

  return (
    <>
      <Button variant="outline" size="sm" onClick={() => setOpen(true)}>
        <WrenchScrewdriverIcon className="mr-2 h-4 w-4" />
        查看参数
      </Button>

      <Dialog
        isOpen={open}
        title="触发器参数"
        subtitle={trigger.name}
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
        <pre className="rounded-md bg-muted p-3 text-xs font-mono">
          {JSON.stringify(trigger.params, null, 2)}
        </pre>
      </Dialog>
    </>
  )
}

export default TriggerParamsDialog
