import { XCircleIcon } from '@heroicons/react/24/outline'
import { UseQueryResult } from '@tanstack/react-query'
import { HTTPError } from 'ky'

import { Button } from '@/components/ui/button'

interface Props {
  query: UseQueryResult<any, HTTPError>
}

const ErrorAlert: React.FC<Props> = ({ query }) => {
  if (!query.isError) {
    return null
  }

  return (
    <div className="flex items-center gap-2 rounded-lg border border-danger/30 bg-danger/5 p-3 text-sm text-danger">
      <XCircleIcon className="h-5 w-5 shrink-0" />
      <span className="flex-1">{query.error?.message ?? '获取数据出错'}</span>
      <Button variant="outline" size="sm" onClick={() => query.refetch()}>
        重试
      </Button>
    </div>
  )
}

export default ErrorAlert
