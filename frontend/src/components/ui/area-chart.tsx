import { Area, AreaChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { cn } from '@/lib/utils'

export const MiniAreaChart: React.FC<{
  data: any[]
  xKey: string
  yKey: string
  height?: number
  valueFormatter?: (n: number) => string
  className?: string
}> = ({ data, xKey, yKey, height = 112, valueFormatter, className }) => (
  <div className={cn('w-full', className)} style={{ height }}>
    <ResponsiveContainer width="100%" height="100%">
      <AreaChart data={data} margin={{ top: 4, right: 4, bottom: 0, left: 0 }}>
        <defs>
          <linearGradient id="fillPrimary" x1="0" y1="0" x2="0" y2="1">
            <stop offset="5%" stopColor="hsl(var(--primary))" stopOpacity={0.35} />
            <stop offset="95%" stopColor="hsl(var(--primary))" stopOpacity={0} />
          </linearGradient>
        </defs>
        <XAxis dataKey={xKey} hide />
        <YAxis hide domain={['auto', 'auto']} />
        <Tooltip
          cursor={{ stroke: 'hsl(var(--border))' }}
          contentStyle={{ background: 'hsl(var(--popover))', border: '1px solid hsl(var(--border))', borderRadius: 8, fontSize: 12, color: 'hsl(var(--popover-foreground))' }}
          formatter={(v) => (valueFormatter ? valueFormatter(Number(v)) : v)}
        />
        <Area type="monotone" dataKey={yKey} stroke="hsl(var(--primary))" strokeWidth={2} fill="url(#fillPrimary)" />
      </AreaChart>
    </ResponsiveContainer>
  </div>
)
