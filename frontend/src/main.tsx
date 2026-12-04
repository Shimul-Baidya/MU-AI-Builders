import '@fontsource-variable/inter'
import '@fontsource/jetbrains-mono/400.css'
import '@fontsource/jetbrains-mono/600.css'
import './styles/index.css'

import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router'
import { Toaster } from 'sonner'
import { App } from './App'
import { OpsProvider } from './state/ops'

const queryClient = new QueryClient({
  defaultOptions: { queries: { refetchInterval: 5000, retry: false, refetchOnWindowFocus: false } },
})

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <OpsProvider>
          <App />
          <Toaster
            position="bottom-right"
            theme="dark"
            toastOptions={{
              unstyled: true,
              classNames: {
                toast:
                  'w-[380px] bg-panel border border-line rounded px-3 py-2 text-fg shadow-[0_8px_24px_rgba(0,0,0,.4)] flex gap-2 items-start',
              },
            }}
          />
        </OpsProvider>
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
)
