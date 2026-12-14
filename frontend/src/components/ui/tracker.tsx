import * as React from 'react'
import { cn } from '@/lib/utils'
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from './tooltip'

export interface TrackerDatum {
  key: React.Key
  toneClass: string // e.g. 'bg-success'
  tooltip?: React.ReactNode
}

export const Tracker: React.FC<{ data: TrackerDatum[]; className?: string }> = ({ data, className }) => {
  if (!data.length) return null
  return (
    <TooltipProvider delayDuration={150}>
      <div className={cn('flex w-full items-center gap-1', className)}>
        {data.map((d) => (
          <Tooltip key={d.key}>
            <TooltipTrigger asChild>
              <span className={cn('h-8 flex-1 cursor-default rounded-sm transition-opacity hover:opacity-80', d.toneClass)} />
            </TooltipTrigger>
            {d.tooltip && (
              <TooltipContent className="text-xs">{d.tooltip}</TooltipContent>
            )}
          </Tooltip>
        ))}
      </div>
    </TooltipProvider>
  )
}
