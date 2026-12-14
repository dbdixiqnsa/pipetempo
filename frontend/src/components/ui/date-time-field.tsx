import * as React from 'react'

import { Button } from '@/components/ui/button'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { TimeInputWithWheels, WheelColumn } from '@/components/ui/time-wheel-picker'
import { cn } from '@/lib/utils'
import { mergeDateInput, splitDateInput } from '@/utils/datetime'

const pad = (n: number) => String(n).padStart(2, '0')

const THIS_YEAR = new Date().getFullYear()
// current year - 1 .. + 10
const YEARS = Array.from({ length: 12 }, (_, i) => THIS_YEAR - 1 + i)
const MONTHS = Array.from({ length: 12 }, (_, i) => i + 1)

function parseYMD(value: string): { y: number; m: number; d: number } {
  const m = /^(\d{4})-(\d{1,2})-(\d{1,2})$/.exec((value ?? '').trim())
  if (!m) return { y: 0, m: 0, d: 0 }
  return { y: Number(m[1]), m: Number(m[2]), d: Number(m[3]) }
}

function daysInMonth(y: number, m: number): number {
  if (!y || m < 1 || m > 12) return 31
  return new Date(y, m, 0).getDate()
}

function todayYMD(): { y: number; m: number; d: number } {
  const t = new Date()
  return { y: t.getFullYear(), m: t.getMonth() + 1, d: t.getDate() }
}

function seedFrom(value: string) {
  const vd = splitDateInput(value).date
  const p = parseYMD(vd)
  return p.y && p.m && p.d ? p : todayYMD()
}

export interface DateTimeFieldProps {
  /** Local "YYYY-MM-DDTHH:MM" (datetime-local format), or "" when unset. */
  value: string
  onChange: (value: string) => void
  disabled?: boolean
  placeholder?: string
  className?: string
}

/**
 * A combined date+time picker using the SAME non-looping scroll-snap wheel style
 * as `TimeWheelPicker` / `DateField`: a single trigger button opens a Popover
 * with 年/月/日 wheels on the left and 时/分 wheels (plus the typeable HH:MM
 * input below them) on the right.
 *
 * Draft + commit: the wheels edit a local draft; the 确定 button commits (and
 * closes), clicking away cancels. The trigger always reflects the committed
 * value. Works in the local "YYYY-MM-DDTHH:MM" format (same as datetime-local),
 * so the caller converts to/from tz-aware ISO at the edges.
 */
const DateTimeField: React.FC<DateTimeFieldProps> = ({
  value,
  onChange,
  disabled,
  placeholder = '选择时刻',
  className,
}) => {
  const [open, setOpen] = React.useState(false)
  const init = seedFrom(value)
  const [y, setY] = React.useState(init.y)
  const [m, setM] = React.useState(init.m)
  const [d, setD] = React.useState(init.d)
  const [time, setTime] = React.useState(splitDateInput(value).time || '00:00')

  // Re-seed the draft from the committed value while closed; leave it while open.
  React.useEffect(() => {
    if (open) return
    const s = seedFrom(value)
    setY(s.y)
    setM(s.m)
    setD(s.d)
    setTime(splitDateInput(value).time || '00:00')
  }, [value, open])

  const dim = daysInMonth(y, m)
  const days = Array.from({ length: dim }, (_, i) => i + 1)

  // Draft update only (clamps the day if month/year shrank); no commit here.
  const setDraft = (ny: number, nm: number, nd: number, nt: string) => {
    const maxD = daysInMonth(ny, nm)
    const cd = nd > maxD ? maxD : nd
    setY(ny)
    setM(nm)
    setD(cd)
    setTime(nt)
  }

  const vd = splitDateInput(value).date
  const vt = splitDateInput(value).time
  const has = !!vd

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <button
          type="button"
          disabled={disabled}
          className={cn(
            'inline-flex h-9 w-full items-center justify-center rounded-md border border-input bg-card px-3 text-sm text-foreground shadow-soft transition-colors',
            'hover:bg-accent hover:text-accent-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
            'disabled:pointer-events-none disabled:opacity-50',
            !has && 'text-muted-foreground',
            className
          )}
        >
          {has
            ? `${parseYMD(vd).y}年${parseYMD(vd).m}月${parseYMD(vd).d}日 ${vt}`
            : placeholder}
        </button>
      </PopoverTrigger>
      <PopoverContent className="w-auto p-3" align="start">
        <div className="flex items-start gap-3">
          <div className="flex items-start justify-center gap-2">
            <WheelColumn
              aria-label="年"
              label="年"
              items={YEARS}
              value={y}
              disabled={disabled}
              onChange={(ny) => setDraft(ny, m, d, time)}
            />
            <WheelColumn
              aria-label="月"
              label="月"
              items={MONTHS}
              value={m}
              disabled={disabled}
              onChange={(nm) => setDraft(y, nm, d, time)}
            />
            <WheelColumn
              aria-label="日"
              label="日"
              items={days}
              value={d}
              disabled={disabled}
              onChange={(nd) => setDraft(y, m, nd, time)}
            />
          </div>
          {/* 时/分 to the RIGHT of 年/月/日; input below the wheels so all
              five wheel columns top-align. */}
          <TimeInputWithWheels
            inputPlacement="below"
            value={time}
            disabled={disabled}
            onChange={(nt) => setDraft(y, m, d, nt)}
          />
        </div>
        <Button
          size="sm"
          className="mt-2 w-full"
          disabled={disabled}
          onClick={() => {
            onChange(mergeDateInput(`${y}-${pad(m)}-${pad(d)}`, time))
            setOpen(false)
          }}
        >
          确定
        </Button>
      </PopoverContent>
    </Popover>
  )
}

export default DateTimeField
