import { Squares2X2Icon, QueueListIcon, ClockIcon } from '@heroicons/react/24/outline'
import type { ElementType } from 'react'

export interface NavItem {
  to: string
  label: string
  icon: ElementType
  /** match-route prefix for active state */
  match: string
}

export const NAV_ITEMS: NavItem[] = [
  { to: '/', label: '仪表盘', icon: Squares2X2Icon, match: '/' },
  { to: '/pipelines', label: '流水线', icon: QueueListIcon, match: '/pipelines' },
  { to: '/runs', label: '运行记录', icon: ClockIcon, match: '/runs' },
]
