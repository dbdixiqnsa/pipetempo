import { MoonIcon, SunIcon, ComputerDesktopIcon } from '@heroicons/react/24/outline'
import { useEffect, useState } from 'react'
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from '@/components/ui/tooltip'

const KEY = 'plomberyTheme'
type Mode = 'light' | 'dark' | 'auto'

const apply = (mode: Mode) => {
  const dark = mode === 'dark' || (mode === 'auto' && window.matchMedia('(prefers-color-scheme: dark)').matches)
  document.documentElement.classList.toggle('dark', dark)
}

const readMode = (): Mode =>
  localStorage.getItem(KEY) === 'dark' ? 'dark' : localStorage.getItem(KEY) === 'light' ? 'light' : 'auto'

const setMode = (mode: Mode) => {
  if (mode === 'auto') localStorage.removeItem(KEY)
  else localStorage.setItem(KEY, mode)
  apply(mode)
}

export const ThemeToggle: React.FC<{ collapsed?: boolean }> = ({ collapsed }) => {
  const [mode, setM] = useState<Mode>(readMode)
  useEffect(() => {
    if (mode !== 'auto') return
    const mq = window.matchMedia('(prefers-color-scheme: dark)')
    const fn = () => apply('auto')
    mq.addEventListener('change', fn)
    return () => mq.removeEventListener('change', fn)
  }, [mode])

  const ICONS = { light: SunIcon, dark: MoonIcon, auto: ComputerDesktopIcon } as const
  const next: Record<Mode, Mode> = { light: 'dark', dark: 'auto', auto: 'light' }
  const LABEL: Record<Mode, string> = { light: '浅色', dark: '深色', auto: '跟随系统' }
  const Icon = ICONS[mode]

  const cycle = () => { const n = next[mode]; setMode(n); setM(n) }

  if (collapsed) {
    return (
      <TooltipProvider delayDuration={200}>
        <Tooltip>
          <TooltipTrigger asChild>
            <button onClick={cycle} aria-label={`主题：${LABEL[mode]}`} className="flex h-9 w-9 items-center justify-center rounded-lg text-muted-foreground transition-colors hover:bg-accent hover:text-foreground">
              <Icon className="h-5 w-5" />
            </button>
          </TooltipTrigger>
          <TooltipContent side="right">主题：{LABEL[mode]}</TooltipContent>
        </Tooltip>
      </TooltipProvider>
    )
  }
  return (
    <button
      onClick={cycle}
      className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-sm text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
    >
      <Icon className="h-5 w-5" />
      <span className="flex-1 text-left">主题</span>
      <span className="text-xs">{LABEL[mode]}</span>
    </button>
  )
}
