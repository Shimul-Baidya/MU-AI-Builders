import type { ReactNode, TdHTMLAttributes, ThHTMLAttributes } from 'react'
import { cn } from '@/lib/utils'

// Table primitives per FRONTEND_DESIGN §5 DataTable: sticky raised header, 32px rows, no zebra.
export function Table({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <div className={cn('overflow-x-auto', className)}>
      <table className="w-full border-collapse type-sm">{children}</table>
    </div>
  )
}
export function THead({ children }: { children: ReactNode }) {
  return <thead className="sticky top-0 bg-raised">{children}</thead>
}
export function Th({ className, numeric, ...p }: ThHTMLAttributes<HTMLTableCellElement> & { numeric?: boolean }) {
  return (
    <th
      className={cn('eyebrow text-[10px] px-3 py-1.5 text-left font-semibold whitespace-nowrap', numeric && 'text-right', className)}
      {...p}
    />
  )
}
export function Tr({ className, onClick, children }: { className?: string; onClick?: () => void; children: ReactNode }) {
  return (
    <tr
      onClick={onClick}
      className={cn('h-8 border-t border-line hover:bg-raised', onClick && 'cursor-pointer', className)}
    >
      {children}
    </tr>
  )
}
export function Td({ className, numeric, mono, ...p }: TdHTMLAttributes<HTMLTableCellElement> & { numeric?: boolean; mono?: boolean }) {
  return (
    <td
      className={cn('px-3 py-1.5 align-middle', numeric && 'text-right tnum', mono && 'font-mono text-[12px]', className)}
      {...p}
    />
  )
}
