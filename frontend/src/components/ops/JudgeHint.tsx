import { Eye } from 'lucide-react'
import type { ReactNode } from 'react'
import { useHints } from '@/state/hints'

/** A small "what judges should see" callout naming the requirement. Hidden unless hints are on (H). */
export function JudgeHint({ req, children }: { req: string; children: ReactNode }) {
  const on = useHints()
  if (!on) return null
  return (
    <div className="flex items-start gap-2 rounded-sm border border-dashed border-human/60 bg-human/8 px-2.5 py-1.5 type-sm" data-testid="judge-hint">
      <Eye className="size-3.5 mt-0.5 shrink-0 text-human" aria-hidden />
      <span>
        <span className="font-mono font-semibold text-human">{req}</span> <span className="text-fg">{children}</span>
      </span>
    </div>
  )
}
