import { ChevronDoubleLeftIcon } from '@heroicons/react/24/outline'
import { NavLink, useLocation } from 'react-router'
import { cn } from '@/lib/utils'
import { Button } from '@/components/ui/button'
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from '@/components/ui/tooltip'
import { NAV_ITEMS } from './nav-items'

export const Sidebar: React.FC<{ collapsed: boolean; onCollapse: () => void; onCloseMobile?: () => void }> = ({
  collapsed,
  onCollapse,
  onCloseMobile,
}) => {
  const { pathname } = useLocation()
  // Match react-router's NavLink active logic without relying on the function-form className
  // (which the current toolchain stringifies instead of invoking).
  const isItemActive = (match: string) =>
    match === '/' ? pathname === '/' : pathname === match || pathname.startsWith(match + '/')

  return (
    <aside
      className={cn(
        'flex h-full flex-col border-r border-border bg-card transition-[width] duration-200',
        collapsed ? 'w-16' : 'w-60'
      )}
    >
      <div className={cn('flex h-14 items-center gap-2 px-4', collapsed && 'justify-center px-0')}>
        {!collapsed && (
          <>
            <svg viewBox="0 0 248 258" fill="none" xmlns="http://www.w3.org/2000/svg" className="h-7 w-7 text-foreground" role="img" aria-label="Logo">
              <path d="M88 221V34C88 26.8203 93.8203 21 101 21H214C221.18 21 227 26.8203 227 34V117.459C227 124.639 221.18 130.459 214 130.459H124.5M50.5 130.459H24.5" stroke="currentColor" strokeWidth="41"/>
              <rect x="52.5" y="221.5" width="70" height="36" rx="2.5" fill="currentColor" stroke="currentColor"/>
              <rect x="36.5" y="94.5" width="70" height="36" rx="2.5" transform="rotate(90 36.5 94.5)" fill="currentColor" stroke="currentColor"/>
            </svg>
            <span className="flex-1 truncate text-sm font-semibold">PipeTempo</span>
          </>
        )}
        <Button
          variant="ghost"
          size="icon"
          onClick={onCollapse}
          aria-label={collapsed ? '展开侧栏' : '收起侧栏'}
          className="shrink-0 text-muted-foreground hover:text-foreground"
        >
          <ChevronDoubleLeftIcon className={cn('h-4 w-4 transition-transform', collapsed && 'rotate-180')} />
        </Button>
      </div>

      <nav className="flex-1 space-y-1 p-2">
        <TooltipProvider delayDuration={200}>
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon
            const active = isItemActive(item.match)
            const link = (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.match === '/'}
                onClick={onCloseMobile}
                className={cn(
                  'flex h-10 items-center gap-3 rounded-lg px-3 text-sm font-medium transition-colors',
                  collapsed && 'justify-center px-0',
                  active
                    ? 'bg-primary/10 text-primary'
                    : 'text-muted-foreground hover:bg-accent hover:text-foreground'
                )}
              >
                <Icon className="h-5 w-5 shrink-0" />
                {!collapsed && <span className="truncate">{item.label}</span>}
              </NavLink>
            )
            if (!collapsed) return link
            return (
              <Tooltip key={item.to}>
                <TooltipTrigger asChild>{link}</TooltipTrigger>
                <TooltipContent side="right">{item.label}</TooltipContent>
              </Tooltip>
            )
          })}
        </TooltipProvider>
      </nav>
    </aside>
  )
}
