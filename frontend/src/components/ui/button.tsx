import { cva, type VariantProps } from 'class-variance-authority'
import { Loader2 } from 'lucide-react'
import type { ButtonHTMLAttributes } from 'react'
import { cn } from '@/lib/utils'

// Restyled shadcn button: 4px radius, no shadow, no ring-offset. One `primary` per screen.
const buttonVariants = cva(
  'inline-flex items-center justify-center gap-1.5 whitespace-nowrap rounded border text-[13px] font-medium transition-colors duration-150 disabled:cursor-not-allowed disabled:opacity-45 [&_svg]:size-4 [&_svg]:stroke-[1.75]',
  {
    variants: {
      variant: {
        primary: 'bg-accent text-accent-fg border-accent hover:brightness-110',
        secondary: 'bg-raised text-fg border-line hover:border-line-strong',
        ghost: 'bg-transparent text-muted border-transparent hover:text-fg hover:bg-raised',
        danger: 'bg-transparent text-crit border-crit hover:bg-crit/12',
        dangerSolid: 'bg-crit text-white border-crit hover:brightness-110',
      },
      size: {
        sm: 'h-7 px-2',
        md: 'h-8 px-3',
        icon: 'h-7 w-7 p-0',
      },
    },
    defaultVariants: { variant: 'secondary', size: 'md' },
  },
)

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement>, VariantProps<typeof buttonVariants> {
  loading?: boolean
  /** Reason shown as tooltip when disabled (FRONTEND_DESIGN §8 role gating). */
  disabledReason?: string
}

export function Button({ className, variant, size, loading, disabled, disabledReason, children, title, ...props }: ButtonProps) {
  const isDisabled = disabled || loading
  return (
    <button
      className={cn(buttonVariants({ variant, size }), className)}
      disabled={isDisabled}
      title={isDisabled && disabledReason ? disabledReason : title}
      {...props}
    >
      {loading && <Loader2 className="animate-spin" />}
      {children}
    </button>
  )
}
