import { useQueryClient } from '@tanstack/react-query'
import { FlaskRound, RotateCcw } from 'lucide-react'
import { setSimulated, useSimulated } from '@/api/connection'
import { api } from '@/api/client'
import { toastInfo } from '@/components/ops/toast'
import { cn } from '@/lib/utils'

/**
 * Explicit switch between the real API and the in-browser lifecycle simulator.
 * The simulator is labelled everywhere it is on (banner + sidebar), so nobody mistakes it for the real backend.
 */
export function SimulationSwitch() {
  const on = useSimulated()
  const qc = useQueryClient()
  const flip = () => {
    setSimulated(!on)
    qc.clear()
    toastInfo(on ? 'Real API' : 'Simulated backend on', on ? 'requests go to the backend again' : 'in-browser lifecycle simulator · nothing reaches the API')
  }
  const reset = async () => {
    await api.post('/admin/reset')
    qc.clear()
    toastInfo('Simulation reset', 'A, B, E, F, G, H reloaded')
  }
  return (
    <div className="px-3 py-2 border-t border-line space-y-1.5">
      <div className="eyebrow text-[10px]">Data source</div>
      <button
        type="button"
        role="switch"
        aria-checked={on}
        onClick={flip}
        className={cn(
          'w-full flex items-center gap-2 rounded-sm border px-2 py-1 type-sm text-left',
          on ? 'border-human text-human bg-human/10' : 'border-line text-muted hover:text-fg',
        )}
        title="Send every request to the in-browser simulator instead of the API"
      >
        <FlaskRound className="size-3.5" aria-hidden />
        <span className="flex-1">{on ? 'Simulated backend' : 'Real API'}</span>
        <span className={cn('h-3.5 w-6 rounded-full relative transition-colors', on ? 'bg-human' : 'bg-line')} aria-hidden>
          <span className={cn('absolute top-0.5 size-2.5 rounded-full bg-bg transition-all', on ? 'left-3' : 'left-0.5')} />
        </span>
      </button>
      {on && (
        <button type="button" onClick={reset} className="flex items-center gap-1.5 type-sm text-muted hover:text-fg">
          <RotateCcw className="size-3" aria-hidden /> Reset simulation
        </button>
      )}
    </div>
  )
}
