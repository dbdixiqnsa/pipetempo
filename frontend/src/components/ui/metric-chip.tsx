import { cn } from '@/lib/utils'

export const MetricChip: React.FC<{
  icon?: React.ElementType
  tone?: string // tailwind text color class e.g. 'text-success'
  className?: string
  children: React.ReactNode
}> = ({ icon: Icon, tone, className, children }) => (
  <span className={cn('inline-flex items-center gap-1.5 rounded-full bg-muted/60 px-2.5 py-1 text-xs font-medium text-muted-foreground', className)}>
    {Icon && <Icon className={cn('h-3.5 w-3.5', tone)} />}
    {tone ? <span className={tone}>{children}</span> : children}
  </span>
)
