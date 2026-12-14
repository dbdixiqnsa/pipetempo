import {
  ClipboardDocumentCheckIcon,
  ClipboardDocumentIcon,
} from '@heroicons/react/24/outline'
import { Button } from '@/components/ui/button'
import { useRef, useState } from 'react'

interface Props {
  className?: string
  content: string
}

const CopyButton: React.FC<Props> = ({ className, content }) => {
  const [isCopied, setCopied] = useState(false)
  const timeout = useRef<ReturnType<typeof setTimeout> | null>(null)

  return (
    <Button
      variant="outline"
      size="icon"
      aria-label="点击复制"
      disabled={isCopied}
      className={className}
      onClick={async () => {
        await navigator.clipboard.writeText(content)

        setCopied(true)

        if (timeout.current) {
          clearTimeout(timeout.current)
        }

        timeout.current = setTimeout(() => setCopied(false), 3000)
      }}
    >
      {isCopied ? (
        <ClipboardDocumentCheckIcon className="h-4 w-4" />
      ) : (
        <ClipboardDocumentIcon className="h-4 w-4" />
      )}
    </Button>
  )
}

export default CopyButton
