import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'

interface PanelProps {
  title?: ReactNode
  actions?: ReactNode
  footer?: ReactNode
  children: ReactNode
  className?: string
  bodyClassName?: string
  id?: string
}

/** FRONTEND_DESIGN §5 Panel: 1px border, 4px radius, 32px header with eyebrow title. */
export function Panel({ title, actions, footer, children, className, bodyClassName, id }: PanelProps) {
  return (
    <section id={id} className={cn('bg-panel border border-line rounded min-w-0', className)}>
      {(title || actions) && (
        <header className="h-8 px-3 flex items-center justify-between gap-2 border-b border-line">
          <h2 className="eyebrow truncate">{title}</h2>
          {actions && <div className="flex items-center gap-1">{actions}</div>}
        </header>
      )}
      <div className={cn('p-3', bodyClassName)}>{children}</div>
      {footer && <footer className="px-3 py-1.5 border-t border-line type-sm text-faint">{footer}</footer>}
    </section>
  )
}
