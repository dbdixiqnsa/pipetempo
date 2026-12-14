import { CheckIcon } from '@heroicons/react/24/outline'
import * as React from 'react'
import { cn } from '@/lib/utils'
import { Badge } from './badge'
import { Button } from './button'
import { Popover, PopoverContent, PopoverTrigger } from './popover'

export interface MultiSelectOption {
  value: string
  label: string
  toneClass?: string // optional color dot class for the option
}

export const MultiSelect: React.FC<{
  options: MultiSelectOption[]
  value: string[]
  onValueChange: (v: string[]) => void
  placeholder?: string
  className?: string
}> = ({ options, value, onValueChange, placeholder = '请选择', className }) => {
  const [open, setOpen] = React.useState(false)
  const labelFor = (v: string) => options.find((o) => o.value === v)?.label ?? v

  const toggle = (v: string) =>
    onValueChange(value.includes(v) ? value.filter((x) => x !== v) : [...value, v])

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button
          type="button"
          variant="outline"
          role="combobox"
          className={cn('h-9 w-full justify-between font-normal', !value.length && 'text-muted-foreground', className)}
        >
          <span className="flex items-center gap-1 truncate">
            {value.length === 0 ? (
              placeholder
            ) : (
              <>
                <Badge variant="muted">{value.length}</Badge>
                <span className="truncate">{value.map(labelFor).join('、')}</span>
              </>
            )}
          </span>
        </Button>
      </PopoverTrigger>
      <PopoverContent className="w-[var(--radix-popover-trigger-width)] p-1" align="start">
        <div className="max-h-60 overflow-auto">
          {options.map((o) => {
            const selected = value.includes(o.value)
            return (
              <button
                key={o.value}
                type="button"
                onClick={() => toggle(o.value)}
                className={cn(
                  'flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-sm transition-colors hover:bg-accent',
                  selected && 'text-foreground'
                )}
              >
                <span className={cn('flex h-4 w-4 items-center justify-center rounded-sm border', selected ? 'border-primary bg-primary text-primary-foreground' : 'border-input')}>
                  {selected && <CheckIcon className="h-3 w-3" />}
                </span>
                {o.toneClass && <span className={cn('h-2 w-2 rounded-full', o.toneClass)} />}
                <span className="flex-1 truncate">{o.label}</span>
              </button>
            )
          })}
        </div>
      </PopoverContent>
  </Popover>
  )
}
