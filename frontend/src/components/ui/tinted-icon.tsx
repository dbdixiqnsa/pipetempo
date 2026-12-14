import { cn } from '@/lib/utils'

const TONE: Record<string, string> = {
  default: 'bg-primary/10 text-primary',
  success: 'bg-success/10 text-success',
  warning: 'bg-warning/10 text-warning',
  danger: 'bg-danger/10 text-danger',
  info: 'bg-info/10 text-info',
  muted: 'bg-muted text-muted-foreground',
}

export const TintedIcon: React.FC<{
  icon: React.ElementType
  tone?: keyof typeof TONE
  size?: 'sm' | 'md'
  className?: string
}> = ({ icon: Icon, tone = 'default', size = 'md', className }) => (
  <span
    className={cn(
      'inline-flex items-center justify-center rounded-lg',
      size === 'sm' ? 'h-7 w-7' : 'h-9 w-9',
      TONE[tone],
      className
    )}
  >
    <Icon className={size === 'sm' ? 'h-4 w-4' : 'h-5 w-5'} />
  </span>
)
