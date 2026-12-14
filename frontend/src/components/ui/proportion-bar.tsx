import { cn } from '@/lib/utils'

export const ProportionBar: React.FC<{ values: { value: number; toneClass: string }[]; className?: string }> = ({ values, className }) => {
  const total = values.reduce((s, v) => s + v.value, 0) || 1
  return (
    <div className={cn('flex h-2 w-full overflow-hidden rounded-full bg-muted', className)}>
      {values.map((v, i) => v.value > 0 && (
        <div key={i} className={cn('h-full', v.toneClass)} style={{ width: `${(v.value / total) * 100}%` }} />
      ))}
    </div>
  )
}
