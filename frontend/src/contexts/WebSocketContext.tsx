import { PropsWithChildren, useEffect } from 'react'
import { useQueryClient } from '@tanstack/react-query'

import { socket } from '@/socket'

interface Props extends PropsWithChildren {}

const WebSocketContext: React.FC<Props> = ({ children }) => {
  const client = useQueryClient()

  useEffect(() => {
    function refresh(event?: { pipeline: string }) {
      client.invalidateQueries({ queryKey: ['runs'] })
      client.invalidateQueries({ queryKey: ['pipelines'] })
      client.invalidateQueries({ queryKey: event ? ['pipeline', event.pipeline] : ['pipeline'] })
    }

    socket.on('connect', refresh)
    socket.on('run-update', refresh)

    return () => {
      socket.off('connect', refresh)
      socket.off('run-update', refresh)
    }
  }, [client])

  return children
}

export default WebSocketContext
