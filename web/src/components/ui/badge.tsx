import * as React from 'react'
import { cva, type VariantProps } from 'class-variance-authority'
import { cn } from '@/lib/utils'

const badgeVariants = cva('inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-caption font-medium leading-4', {
  variants: {
    variant: {
      default: 'border-border bg-muted text-muted-foreground',
      good: 'border-good/30 bg-good/10 text-good',
      warn: 'border-warn/30 bg-warn/10 text-warn',
      bad: 'border-bad/30 bg-bad/10 text-bad',
      accent: 'border-accent/30 bg-accent/10 text-accent',
    },
  },
  defaultVariants: { variant: 'default' },
})

export function Badge({ className, variant, ...props }: React.HTMLAttributes<HTMLSpanElement> & VariantProps<typeof badgeVariants>) {
  return <span className={cn(badgeVariants({ variant }), className)} {...props} />
}
