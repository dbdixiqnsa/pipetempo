import * as React from 'react'

import { Input } from '@/components/ui/input'
import {
  formatTimeTyping,
  isOutOfRangeTimeText,
  maskCaretPos,
  parseLooseTime,
} from '@/utils/datetime'
import { cn } from '@/lib/utils'

const pad = (n: number) => String(n).padStart(2, '0')

/** Geometry of a wheel column. VISIBLE must be odd so there is a single middle
 * row. SPACER insets the top/bottom of the scroll content so the first and
 * last items can still reach the centered selection band. */
const ITEM_H = 36 // px – height of each selectable row
const VISIBLE = 5 // rows visible at once (odd)
const SPACER = ITEM_H * ((VISIBLE - 1) / 2) // 72px with the defaults above

const HOURS = Array.from({ length: 24 }, (_, i) => i)
const MINUTES = Array.from({ length: 60 }, (_, i) => i)

function clamp(n: number, min: number, max: number) {
  return Math.max(min, Math.min(max, n))
}

/** Parse an "HH:MM" string into { hour, minute }. Out-of-range components are
 * clamped; empty/malformed -> 00:00. */
function parseHM(value: string): { hour: number; minute: number } {
  const m = /^(\d{1,2}):(\d{1,2})/.exec((value ?? '').trim())
  if (!m) return { hour: 0, minute: 0 }
  return {
    hour: clamp(Number(m[1]) || 0, 0, 23),
    minute: clamp(Number(m[2]) || 0, 0, 59),
  }
}

export interface WheelColumnProps {
  items: number[]
  value: number
  onChange: (n: number) => void
  disabled?: boolean
  /** Optional visible header label above the column (e.g. "时"). */
  label?: string
  'aria-label': string
}

/**
 * A single non-looping, scroll-snap column.
 *
 * Invariant: with symmetric SPACER insets, centering item `i` requires exactly
 * `scrollTop = i * ITEM_H` (item 0 centers at 0; the last item centers at the
 * max scroll position). That keeps external value-sync and scroll-driven change
 * reporting trivial and free of feedback loops. `overscroll-contain` guarantees
 * the wheel never wraps and never scrolls the page behind it.
 */
export const WheelColumn: React.FC<WheelColumnProps> = ({
  items,
  value,
  onChange,
  disabled,
  label,
  ...rest
}) => {
  const ref = React.useRef<HTMLDivElement>(null)
  const scrollTimer = React.useRef<number | undefined>(undefined)

  // Latest props for the stable (non-passive) wheel listener below, so it always
  // sees fresh state without re-binding on every value change.
  const valueRef = React.useRef(value)
  valueRef.current = value
  const itemsRef = React.useRef(items)
  itemsRef.current = items
  const onChangeRef = React.useRef(onChange)
  onChangeRef.current = onChange
  const wheelAccum = React.useRef(0)

  // External value -> scroll position. useLayoutEffect so the wheel sits on the
  // right row before first paint (no visible jump on open). The guard prevents
  // re-scrolling to the spot the user just scrolled to (avoids a loop).
  React.useLayoutEffect(() => {
    const el = ref.current
    if (!el) return
    const idx = items.indexOf(value)
    if (idx < 0) return
    const target = idx * ITEM_H
    if (Math.abs(el.scrollTop - target) > 1) el.scrollTop = target
  }, [value, items])

  // Scroll -> value. Reported once scrolling settles (trailing debounce) so the
  // parent isn't thrashed on every intermediate frame; the centered band is the
  // live selection indicator in the meantime.
  const handleScroll = () => {
    const el = ref.current
    if (!el) return
    window.clearTimeout(scrollTimer.current)
    scrollTimer.current = window.setTimeout(() => {
      const idx = clamp(Math.round(el.scrollTop / ITEM_H), 0, items.length - 1)
      const next = items[idx]
      if (next !== value) onChange(next)
    }, 90)
  }

  React.useEffect(() => () => window.clearTimeout(scrollTimer.current), [])

  // Mouse wheel: drive exactly ONE step per notch. The native wheel delta (often
  // ~100px) would otherwise scroll ~3 items per notch past scroll-snap, skipping
  // values. We preventDefault on a non-passive listener and step by sign,
  // accumulating small (trackpad) deltas up to ITEM_H. Touch / drag scrolling
  // keeps using the native scroll-snap path above.
  React.useEffect(() => {
    const el = ref.current
    if (!el || disabled) return
    const onWheel = (e: WheelEvent) => {
      e.preventDefault()
      // Discard pending momentum when the direction reverses.
      if (
        wheelAccum.current !== 0 &&
        Math.sign(wheelAccum.current) !== Math.sign(e.deltaY)
      ) {
        wheelAccum.current = 0
      }
      wheelAccum.current += e.deltaY
      if (Math.abs(wheelAccum.current) < ITEM_H) return
      // Consume exactly one step; drop the remainder so one notch == one step.
      wheelAccum.current = 0
      const dir = e.deltaY > 0 ? 1 : -1
      const its = itemsRef.current
      const idx = its.indexOf(valueRef.current)
      const nextIdx = clamp(idx + dir, 0, its.length - 1)
      if (nextIdx !== idx) onChangeRef.current(its[nextIdx])
    }
    el.addEventListener('wheel', onWheel, { passive: false })
    return () => el.removeEventListener('wheel', onWheel)
  }, [disabled])

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (disabled) return
    const idx = items.indexOf(value)
    const last = items.length - 1
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      onChange(items[clamp(idx + 1, 0, last)])
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      onChange(items[clamp(idx - 1, 0, last)])
    } else if (e.key === 'PageDown') {
      e.preventDefault()
      onChange(items[clamp(idx + (VISIBLE - 1), 0, last)])
    } else if (e.key === 'PageUp') {
      e.preventDefault()
      onChange(items[clamp(idx - (VISIBLE - 1), 0, last)])
    } else if (e.key === 'Home') {
      e.preventDefault()
      onChange(items[0])
    } else if (e.key === 'End') {
      e.preventDefault()
      onChange(items[last])
    }
  }

  return (
    <div className="flex flex-col items-center">
      {label ? (
        <div className="mb-1 text-xs text-muted-foreground">{label}</div>
      ) : null}
      <div className="relative w-[52px]">
        {/* centered selection band (behind the scrolling numbers) */}
        <div className="pointer-events-none absolute inset-x-0 top-1/2 z-0 h-9 -translate-y-1/2 rounded-md bg-accent/70 ring-1 ring-inset ring-border" />
        <div
          ref={ref}
          tabIndex={disabled ? -1 : 0}
          onScroll={handleScroll}
          onKeyDown={onKeyDown}
          role="listbox"
          aria-label={rest['aria-label']}
          aria-valuenow={value}
          aria-valuemin={items[0]}
          aria-valuemax={items[items.length - 1]}
          className={cn(
            'relative z-10 h-[180px] snap-y snap-mandatory overflow-y-auto overscroll-contain rounded-md outline-none',
            '[&::-webkit-scrollbar]:hidden [scrollbar-width:none] [-ms-overflow-style:none]',
            'focus-visible:ring-2 focus-visible:ring-ring',
            disabled && 'pointer-events-none opacity-50'
          )}
        >
          <div style={{ height: SPACER }} aria-hidden />
          {items.map((n) => (
            <div
              key={n}
              role="option"
              aria-selected={n === value}
              className="flex snap-center items-center justify-center"
              style={{ height: ITEM_H }}
            >
              <span
                className={cn(
                  'text-sm tabular-nums transition-colors',
                  n === value ? 'font-semibold text-foreground' : 'text-muted-foreground'
                )}
              >
                {pad(n)}
              </span>
            </div>
          ))}
          <div style={{ height: SPACER }} aria-hidden />
        </div>
        {/* top/bottom fade (in front, dims edge rows; center stays transparent) */}
        <div className="pointer-events-none absolute inset-0 z-20 rounded-md bg-gradient-to-b from-popover via-transparent to-popover" />
      </div>
    </div>
  )
}

export interface TimeWheelPickerProps {
  /** "HH:MM". Empty/malformed is treated as "00:00". */
  value: string
  onChange: (value: string) => void
  /** Disable pointer + keyboard interaction and dim the wheels. */
  disabled?: boolean
  className?: string
}

/**
 * Two-column (hour/minute) non-looping scroll-snap time picker.
 *
 * Hours run 00..23 and minutes 00..59 (1-minute step). Both columns start at 00
 * at the top and end at their maximum at the bottom, with no wrap-around — this
 * replaces the native `<input type="time">` whose wheel loops past the ends.
 * Each column carries a Chinese header label (时 / 分). Controlled via
 * `value`/`onChange`; usable inline or inside a Popover.
 */
const TimeWheelPicker: React.FC<TimeWheelPickerProps> = ({
  value,
  onChange,
  disabled,
  className,
}) => {
  const { hour, minute } = parseHM(value)
  return (
    <div className={cn('flex items-center justify-center gap-2', className)}>
      <WheelColumn
        aria-label="小时"
        label="时"
        items={HOURS}
        value={hour}
        disabled={disabled}
        onChange={(h) => onChange(`${pad(h)}:${pad(minute)}`)}
      />
      <WheelColumn
        aria-label="分钟"
        label="分"
        items={MINUTES}
        value={minute}
        disabled={disabled}
        onChange={(m) => onChange(`${pad(hour)}:${pad(m)}`)}
      />
    </div>
  )
}

/**
 * Masked "HH:MM" typing for the time inputs: the returned onChange handler
 * runs the fresh text through formatTimeTyping (so the ":" is always visible)
 * and emits parseLooseTime-committed values. The caret is preserved across
 * the mask's transformations per maskCaretPos: after typing a digit it sits
 * right after that digit (the last one), even when the mask repositioned the
 * colon; after a deletion it shifts by the local length delta.
 */
export function useMaskedTimeInput(
  text: string,
  setText: (t: string) => void,
  value: string,
  onChange: (v: string) => void
) {
  const inputRef = React.useRef<HTMLInputElement | null>(null)
  const caretRef = React.useRef<number | null>(null)
  const rafRef = React.useRef<number | undefined>(undefined)

  const applyCaret = () => {
    const el = inputRef.current
    if (el && caretRef.current != null) {
      const c = Math.max(0, Math.min(caretRef.current, el.value.length))
      el.setSelectionRange(c, c)
      caretRef.current = null
    }
  }

  // Pre-paint application when the keystroke caused a re-render (the common
  // path). Only acts while a keystroke is pending its caret fix.
  React.useLayoutEffect(applyCaret)
  React.useEffect(
    () => () => {
      if (rafRef.current !== undefined) window.cancelAnimationFrame(rafRef.current)
    },
    []
  )

  const handleChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const el = e.currentTarget
    const raw = el.value
    const t = formatTimeTyping(raw)
    // Insertion vs deletion decides the caret rule (maskCaretPos). Prefer the
    // native inputType (also catches select-all+type, where net length
    // shrinks but the user is typing); fall back to net length growth.
    const inputType = (e.nativeEvent as InputEvent).inputType ?? ''
    const isInsert = inputType
      ? inputType.startsWith('insert')
      : raw.length > text.length
    caretRef.current = maskCaretPos(raw, t, el.selectionStart ?? raw.length, isInsert)
    // Sync the DOM value RIGHT HERE. When the mask output equals the previous
    // state (backspacing the auto-colon: "09:" -> raw "09" -> t "09:"), the
    // setText below bails out with NO re-render, so the layout effect never
    // runs and React's controlled-value restore would reset the caret to the
    // end (behind the resurrecting colon) — deletion got permanently stuck on
    // the hour. Writing the value ourselves keeps DOM and state consistent in
    // the bailout case and makes React's restore a no-op, so the caret fix
    // survives.
    if (el.value !== t) el.value = t
    // Backstop for the no-re-render path: apply the caret once the event
    // settles. No-op when the layout effect already applied it.
    rafRef.current = window.requestAnimationFrame(applyCaret)
    setText(t)
    const parsed = parseLooseTime(t)
    if (parsed && parsed !== value) onChange(parsed)
  }

  return { inputRef, handleChange }
}

export interface TimeInputWithWheelsProps {
  /** "HH:MM". Empty/malformed is treated as "00:00" by the wheels. */
  value: string
  onChange: (value: string) => void
  /** Disable pointer + keyboard interaction and dim the wheels. */
  disabled?: boolean
  className?: string
  /** Where the typeable input sits relative to the wheels. "below" aligns the
   * wheel columns' tops when this component is placed NEXT TO other wheel
   * columns (e.g. DateTimeField's 年/月/日 row). Default "above". */
  inputPlacement?: 'above' | 'below'
}

/**
 * TimeWheelPicker with a manually typeable "HH:MM" input (above the wheels by
 * default, below via inputPlacement), two-way synced: typing a parseable value
 * emits it (and moves the wheels), turning the wheels rewrites the input.
 * Unparseable text gets a red border and leaves the wheels untouched; garbage
 * reverts to `value` on blur, while an intentionally cleared field stays
 * empty.
 */
export const TimeInputWithWheels: React.FC<TimeInputWithWheelsProps> = ({
  value,
  onChange,
  disabled,
  className,
  inputPlacement = 'above',
}) => {
  const [text, setText] = React.useState(value)
  const { inputRef, handleChange } = useMaskedTimeInput(text, setText, value, onChange)

  // External value -> text. Re-seed ONLY when the user's current text doesn't
  // normalize to the incoming value, so typing (which emits and re-receives
  // the same value) never rewrites the field under the caret.
  React.useEffect(() => {
    if (parseLooseTime(text) !== value) setText(value)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value])

  const commitOnLeave = () => {
    const parsed = parseLooseTime(text)
    if (parsed) {
      if (parsed !== value) onChange(parsed)
      setText(parsed) // normalize display ("9:3" -> "09:03")
    } else if (text !== '') {
      setText(value) // garbage reverts; an intentional clear stays empty
    }
  }

  const inputEl = (
    <Input
      ref={inputRef}
      value={text}
      disabled={disabled}
      placeholder="HH:MM"
      inputMode="numeric"
      aria-label="手动输入时间"
      onChange={handleChange}
      onBlur={commitOnLeave}
      onKeyDown={(e) => {
        if (e.key === 'Enter') e.currentTarget.blur()
        else if (e.key === 'Escape') {
          setText(value)
          e.currentTarget.blur()
        }
      }}
      className={cn(
        'h-8 w-[110px] text-center tabular-nums',
        isOutOfRangeTimeText(text) && 'border-danger focus-visible:ring-danger'
      )}
    />
  )

  return (
    <div className={cn('flex flex-col items-center gap-2', className)}>
      {inputPlacement === 'above' ? inputEl : null}
      <TimeWheelPicker value={value} onChange={onChange} disabled={disabled} />
      {inputPlacement === 'below' ? inputEl : null}
    </div>
  )
}

export default TimeWheelPicker
