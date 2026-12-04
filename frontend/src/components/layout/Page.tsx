import type { ReactNode } from 'react'

export function Page({ title, actions, children }: { title: ReactNode; actions?: ReactNode; children: ReactNode }) {
  return (
    <div className="p-4 space-y-3 max-w-[1600px]">
      <div className="flex items-center justify-between gap-3 min-h-8">
        <h1 className="type-page">{title}</h1>
        {actions && <div className="flex items-center gap-2">{actions}</div>}
      </div>
      {children}
    </div>
  )
}
