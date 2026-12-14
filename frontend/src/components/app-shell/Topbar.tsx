import { Bars3Icon } from '@heroicons/react/24/outline'
import { useState } from 'react'
import { cn } from '@/lib/utils'

export const Topbar: React.FC<{
  onOpenMobile: () => void
  breadcrumbs?: React.ReactNode
  actions?: React.ReactNode
}> = ({ onOpenMobile, breadcrumbs, actions }) => (
  <header className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b border-border bg-background/80 px-4 backdrop-blur md:px-6">
    <button
      onClick={onOpenMobile}
      className="rounded-md p-2 text-muted-foreground hover:bg-accent hover:text-foreground md:hidden"
      aria-label="打开菜单"
    >
      <Bars3Icon className="h-5 w-5" />
    </button>
    <div className="min-w-0 flex-1">{breadcrumbs}</div>
    {actions && <div className="flex items-center gap-2">{actions}</div>}
  </header>
)
