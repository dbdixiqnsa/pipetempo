import { cn } from '@/lib/utils'
import { Card } from './card'

export const StatTile: React.FC<{
  label: string
  value: React.ReactNode
  hint?: React.ReactNode
  icon?: React.ElementType
  className?: string
  children?: React.ReactNode // sparkline etc.
}> = ({ label, value, hint, icon: Icon, className, children }) => (
  <Card className={cn('relative overflow-hidden p-5', className)}>
    <div className="pointer-events-none absolute inset-x-0 top-0 h-16 bg-gradient-to-b from-primary/5 to-transparent" />
    <div className="relative flex items-start justify-between">
      <p className="text-sm text-muted-foreground">{label}</p>
      {Icon && <Icon className="h-4 w-4 text-muted-foreground" />}
    </div>
    <div className="relative mt-2 text-3xl font-semibold tabular-nums tracking-tight">{value}</div>
    {(hint || children) && (
      <div className="relative mt-1 flex items-center gap-2 text-xs text-muted-foreground">
        {hint}
        {children}
      </div>
    )}
  </Card>
)
