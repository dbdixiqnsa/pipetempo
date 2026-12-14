import {
  CheckCircleIcon,
  ClockIcon,
  ExclamationTriangleIcon,
  ForwardIcon,
  NoSymbolIcon,
  StopCircleIcon,
  XCircleIcon,
} from '@heroicons/react/24/outline'
import { format, addMinutes } from 'date-fns'
import { zhCN } from 'date-fns/locale'

import { PipelineRunStatus } from './types'
import { RunningIcon } from './components/RunningIcon'

type ExtendedStatus = PipelineRunStatus | 'warning'

export const STATUS_ICONS: Record<ExtendedStatus, React.ElementType<any>> = {
  queued: ClockIcon,
  pending: NoSymbolIcon,
  completed: CheckCircleIcon,
  failed: XCircleIcon,
  cancelled: StopCircleIcon,
  running: RunningIcon,
  skipped: ForwardIcon,
  warning: ExclamationTriangleIcon,
}

export const formatDateTime = (date: Date, utc: boolean = false): string => {
  if (utc) {
    const finalDate = addMinutes(date, date.getTimezoneOffset())
    return format(finalDate, 'yyyy年M月d日 HH:mm:ss', { locale: zhCN }) + ' (UTC)'
  } else {
    return format(date, 'yyyy年M月d日 HH:mm:ss', { locale: zhCN })
  }
}

export const formatTime = (date: Date, utc: boolean = false) => {
  if (utc) {
    const finalDate = addMinutes(date, date.getTimezoneOffset())
    return format(finalDate, 'HH:mm:ss') + ' (UTC)'
  } else {
    return format(date, 'HH:mm:ss')
  }
}

/** 运行耗时比例条两端的紧凑时刻标签:includeDate 为真时输出 "8月12日 18:30:48",
 * 否则输出 "18:30:48"。配合「开始/结束」小标签使用,使该值明确读作"时刻"而非"耗时"。 */
export const formatRunTimestamp = (date: Date, includeDate: boolean): string =>
  format(date, includeDate ? 'M月d日 HH:mm:ss' : 'HH:mm:ss')

const numberFormatter = new Intl.NumberFormat()

export const formatNumber = (value: number) => numberFormatter.format(value)
