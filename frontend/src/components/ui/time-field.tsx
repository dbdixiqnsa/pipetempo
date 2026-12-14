import * as React from 'react'
import { ClockIcon } from '@heroicons/react/24/outline'

import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { TimeInputWithWheels, useMaskedTimeInput } from '@/components/ui/time-wheel-picker'
import { isOutOfRangeTimeText, parseLooseTime } from '@/utils/datetime'
import { cn } from '@/lib/utils'

export interface TimeFieldProps {
  /** "HH:MM", or "" when unset. */
  value: string
  onChange: (value: string) => void
  disabled?: boolean
  placeholder?: string
  className?: string
}

/**
 * A time field you can TYPE into directly: Enter/blur commits a leniently
 * parsed "HH:MM" (see parseLooseTime). An intentionally CLEARED field stays
 * empty (the model keeps the last valid value — only garbage reverts); Esc
 * cancels. The clock icon on the right opens the 时/分 wheel picker in a
 * Popover — draft + commit like `DateField`: wheels and the popover input
 * edit a local draft, the 确定 button commits (and closes), clicking away
 * cancels. The trigger always reflects the committed value.
 */
const TimeField: React.FC<TimeFieldProps> = ({
  value,
  onChange,
  disabled,
  placeholder = '--:--',
  className,
}) => {
  const [open, setOpen] = React.useState(false)
  const [draft, setDraft] = React.useState(value || '00:00')

  // Re-seed the draft from the committed value while closed; leave it while open.
  React.useEffect(() => {
    if (open) return
    setDraft(value || '00:00')
  }, [value, open])

  // The inline-typing text state. Re-seed from the committed value ONLY when
  // the user's current text doesn't normalize to it — so typing (which emits
  // and re-receives the same value) never rewrites the field under the caret,
  // and an intentionally cleared field stays empty on blur.
  const [text, setText] = React.useState(value)
  const { inputRef, handleChange } = useMaskedTimeInput(text, setText, value, onChange)
  React.useEffect(() => {
    if (parseLooseTime(text) !== value) setText(value)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value])

  const commitText = () => {
    const parsed = parseLooseTime(text)
    if (parsed) {
      if (parsed !== value) onChange(parsed)
      setText(parsed) // normalize display ("9:3" -> "09:03")
    } else if (text !== '') {
      setText(value) // garbage reverts; an intentional clear stays empty
    }
  }

  return (
    <div className={cn('relative', className)}>
      <Input
        ref={inputRef}
        value={text}
        disabled={disabled}
        placeholder={placeholder}
        inputMode="numeric"
        aria-label="时间"
        onBlur={commitText}
        onChange={handleChange}
        onKeyDown={(e) => {
          if (e.key === 'Enter') e.currentTarget.blur()
          else if (e.key === 'Escape') {
            setText(value)
            e.currentTarget.blur()
          }
        }}
        className={cn(
          'w-[150px] pr-9 tabular-nums',
          isOutOfRangeTimeText(text) && 'border-danger focus-visible:ring-danger'
        )}
      />
      <Popover open={open} onOpenChange={setOpen}>
        <PopoverTrigger asChild>
          <button
            type="button"
            disabled={disabled}
            aria-label="打开时间滚轮选择"
            className="absolute right-1 top-1/2 inline-flex h-7 w-7 -translate-y-1/2 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-accent hover:text-accent-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:pointer-events-none disabled:opacity-50"
          >
            <ClockIcon className="h-4 w-4" />
          </button>
        </PopoverTrigger>
        <PopoverContent className="w-auto p-3" align="start">
          <TimeInputWithWheels value={draft} onChange={setDraft} disabled={disabled} />
          <Button
            size="sm"
            className="mt-2 w-full"
            disabled={disabled}
            onClick={() => {
              onChange(draft)
              setOpen(false)
            }}
          >
            确定
          </Button>
        </PopoverContent>
      </Popover>
    </div>
  )
}

export default TimeField
