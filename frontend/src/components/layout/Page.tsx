import type { ReactNode } from 'react'
import { JudgeHint } from '@/components/ops/JudgeHint'

/** `hint`: what a judge should see on this screen and which requirement it proves (hidden unless hints are on). */
export function Page({ title, actions, hint, children }: { title: ReactNode; actions?: ReactNode; hint?: [string, ReactNode]; children: ReactNode }) {
  return (
    <div className="p-4 space-y-3 max-w-[1600px]">
      <div className="flex items-center justify-between gap-3 min-h-8">
        <h1 className="type-page">{title}</h1>
        {actions && <div className="flex items-center gap-2">{actions}</div>}
      </div>
      {hint && <JudgeHint req={hint[0]}>{hint[1]}</JudgeHint>}
      {children}
    </div>
  )
}
