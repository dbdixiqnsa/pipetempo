import { useEffect, useState } from 'react'
import { Outlet } from 'react-router'
import { cn } from '@/lib/utils'
import { Sidebar } from './Sidebar'
import { Topbar } from './Topbar'
import { RouteBreadcrumbs } from './RouteBreadcrumbs'
import { ThemeToggle } from './ThemeToggle'

const COLLAPSE_KEY = 'plomberySidebarCollapsed'

export const AppShell: React.FC = () => {
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem(COLLAPSE_KEY) === '1')
  const [mobileOpen, setMobileOpen] = useState(false)

  useEffect(() => {
    localStorage.setItem(COLLAPSE_KEY, collapsed ? '1' : '0')
  }, [collapsed])

  return (
    <div className="flex h-screen overflow-hidden bg-background">
      <div className="hidden md:flex">
        <Sidebar collapsed={collapsed} onCollapse={() => setCollapsed((c) => !c)} />
      </div>

      {/* Mobile drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-40 md:hidden">
          <div className="absolute inset-0 bg-black/40" onClick={() => setMobileOpen(false)} />
          <div className="absolute left-0 top-0 h-full">
            <Sidebar collapsed={false} onCollapse={() => setMobileOpen(false)} onCloseMobile={() => setMobileOpen(false)} />
          </div>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <Topbar onOpenMobile={() => setMobileOpen(true)} breadcrumbs={<RouteBreadcrumbs />} actions={<ThemeToggle collapsed />} />
        <main className={cn('flex-1 overflow-y-auto')}>
          <div className="mx-auto w-full max-w-[1400px] p-4 md:p-6 lg:p-8">
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  )
}
