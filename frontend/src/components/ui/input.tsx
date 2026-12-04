import type { InputHTMLAttributes, SelectHTMLAttributes, TextareaHTMLAttributes } from 'react'
import { cn } from '@/lib/utils'

const base =
  'h-8 rounded border border-line bg-bg px-2 text-[13px] text-fg placeholder:text-faint focus:border-line-strong focus:outline-none disabled:opacity-45'

export function Input({ className, ...p }: InputHTMLAttributes<HTMLInputElement>) {
  return <input className={cn(base, className)} {...p} />
}

export function Select({ className, children, ...p }: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select className={cn(base, 'pr-6', className)} {...p}>
      {children}
    </select>
  )
}

export function Textarea({ className, ...p }: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea className={cn(base, 'h-auto py-1.5 font-mono text-[12px] leading-[18px]', className)} {...p} />
}

export function Label({ children, className }: { children: React.ReactNode; className?: string }) {
  return <span className={cn('eyebrow block mb-1', className)}>{children}</span>
}
