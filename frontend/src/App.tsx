import { QueryClientProvider, QueryClient } from '@tanstack/react-query'
import { BrowserRouter } from 'react-router'

import '@/globals.css'
import Router from './Router'
import WebSocketContext from './contexts/WebSocketContext'
import { Toaster } from 'sonner'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: false,
    },
  },
})

function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <WebSocketContext>
        <BrowserRouter>
          <Router />
          <Toaster richColors position="top-center" closeButton />
        </BrowserRouter>
      </WebSocketContext>
    </QueryClientProvider>
  )
}

export default App
