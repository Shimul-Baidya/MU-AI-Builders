import { X } from 'lucide-react'
import { useEffect, useRef, type ReactNode } from 'react'
import { cn } from '@/lib/utils'

interface DialogProps {
  open: boolean
  onClose: () => void
  title: ReactNode
  children: ReactNode
  footer?: ReactNode
  className?: string
}

/** Blocking modal (FRONTEND_DESIGN §8: approve/close are the only blocking dialogs). Esc closes, focus moves inside. */
export function Dialog({ open, onClose, title, children, footer, className }: DialogProps) {
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const prev = document.activeElement as HTMLElement | null
    const first = ref.current?.querySelector<HTMLElement>('textarea, input, select, button:not([data-close])')
    first?.focus()
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => {
      window.removeEventListener('keydown', onKey)
      prev?.focus()
    }
  }, [open, onClose])
  if (!open) return null
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center bg-black/60 pt-[10vh]" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div ref={ref} role="dialog" aria-modal="true" className={cn('w-[560px] max-w-[92vw] bg-panel border border-line-strong rounded', className)}>
        <header className="h-9 px-3 flex items-center justify-between border-b border-line">
          <h2 className="eyebrow">{title}</h2>
          <button data-close aria-label="Close" onClick={onClose} className="text-muted hover:text-fg">
            <X className="size-4" />
          </button>
        </header>
        <div className="p-3 space-y-3 max-h-[65vh] overflow-y-auto">{children}</div>
        {footer && <footer className="px-3 py-2 border-t border-line flex justify-end gap-2">{footer}</footer>}
      </div>
    </div>
  )
}
