import * as React from 'react'

import { Button } from '@/components/ui/button'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { WheelColumn } from '@/components/ui/time-wheel-picker'
import { cn } from '@/lib/utils'

const pad = (n: number) => String(n).padStart(2, '0')

const THIS_YEAR = new Date().getFullYear()
// current year - 1 .. + 10: covers near-past and a decade of future scheduling
const YEARS = Array.from({ length: 12 }, (_, i) => THIS_YEAR - 1 + i)
const MONTHS = Array.from({ length: 12 }, (_, i) => i + 1)

/** Parse a "YYYY-MM-DD" string; empty/malformed -> zeros. */
function parseYMD(value: string): { y: number; m: number; d: number } {
  const m = /^(\d{4})-(\d{1,2})-(\d{1,2})$/.exec((value ?? '').trim())
  if (!m) return { y: 0, m: 0, d: 0 }
  return { y: Number(m[1]), m: Number(m[2]), d: Number(m[3]) }
}

/** Last day of month `m` (1-12) in year `y`. Returns 31 for unset/invalid. */
function daysInMonth(y: number, m: number): number {
  if (!y || m < 1 || m > 12) return 31
  return new Date(y, m, 0).getDate()
}

/** Today's local year/month/day (the default the wheels sit on when unset). */
function todayYMD(): { y: number; m: number; d: number } {
  const t = new Date()
  return { y: t.getFullYear(), m: t.getMonth() + 1, d: t.getDate() }
}

function seedFrom(value: string) {
  const p = parseYMD(value)
  return p.y && p.m && p.d ? p : todayYMD()
}

export interface DateFieldProps {
  /** "YYYY-MM-DD", or "" when unset. */
  value: string
  onChange: (value: string) => void
  disabled?: boolean
  className?: string
}

/**
 * A year-first Chinese date picker using the SAME non-looping scroll-snap wheel
 * style as `TimeWheelPicker` (年 / 月 / 日 columns), shown in a Popover on click.
 *
 * Draft + commit: turning a wheel only edits a local draft; the 确定 button
 * commits it (and closes). Clicking away cancels. The trigger always reflects
 * the committed value.
 */
const DateField: React.FC<DateFieldProps> = ({ value, onChange, disabled, className }) => {
  const [open, setOpen] = React.useState(false)
  const init = seedFrom(value)
  const [y, setY] = React.useState(init.y)
  const [m, setM] = React.useState(init.m)
  const [d, setD] = React.useState(init.d)

  // Re-seed the draft from the committed value while closed (external changes /
  // clear). Never touch the draft while the popover is open.
  React.useEffect(() => {
    if (open) return
    const s = seedFrom(value)
    setY(s.y)
    setM(s.m)
    setD(s.d)
  }, [value, open])

  const dim = daysInMonth(y, m)
  const days = Array.from({ length: dim }, (_, i) => i + 1)

  // Draft update only (clamps the day if month/year shrank); no commit here.
  const setDraft = (ny: number, nm: number, nd: number) => {
    const maxD = daysInMonth(ny, nm)
    const cd = nd > maxD ? maxD : nd
    setY(ny)
    setM(nm)
    setD(cd)
  }

  const parsed = parseYMD(value)
  const set = parsed.y && parsed.m && parsed.d

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <button
          type="button"
          disabled={disabled}
          className={cn(
            'inline-flex h-9 w-[150px] items-center justify-center rounded-md border border-input bg-card px-3 text-sm text-foreground shadow-soft transition-colors',
            'hover:bg-accent hover:text-accent-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
            'disabled:pointer-events-none disabled:opacity-50',
            !set && 'text-muted-foreground',
            className
          )}
        >
          {set ? `${parsed.y}年${parsed.m}月${parsed.d}日` : '选择日期'}
        </button>
      </PopoverTrigger>
      <PopoverContent className="w-auto p-3" align="start">
        <div className="flex items-center justify-center gap-2">
          <WheelColumn
            aria-label="年"
            label="年"
            items={YEARS}
            value={y}
            disabled={disabled}
            onChange={(ny) => setDraft(ny, m, d)}
          />
          <WheelColumn
            aria-label="月"
            label="月"
            items={MONTHS}
            value={m}
            disabled={disabled}
            onChange={(nm) => setDraft(y, nm, d)}
          />
          <WheelColumn
            aria-label="日"
            label="日"
            items={days}
            value={d}
            disabled={disabled}
            onChange={(nd) => setDraft(y, m, nd)}
          />
        </div>
        <Button
          size="sm"
          className="mt-2 w-full"
          disabled={disabled}
          onClick={() => {
            onChange(`${y}-${pad(m)}-${pad(d)}`)
            setOpen(false)
          }}
        >
          确定
        </Button>
      </PopoverContent>
    </Popover>
  )
}

export default DateField
