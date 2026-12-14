import {
  Dialog as RadixDialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { PropsWithChildren, ReactNode } from 'react'

interface Props extends PropsWithChildren {
  footer?: ReactNode
  isOpen: boolean
  subtitle?: string
  title?: string
  onClose: () => any
}

const Dialog: React.FC<Props> = ({ children, footer, isOpen, subtitle, title, onClose }) => (
  <RadixDialog open={isOpen} onOpenChange={(o) => { if (!o) onClose() }}>
    <DialogContent>
      {(title || subtitle) && (
        <DialogHeader>
          {title && <DialogTitle>{title}</DialogTitle>}
          {subtitle && <DialogDescription>{subtitle}</DialogDescription>}
        </DialogHeader>
      )}
      {/* min-w-0: 否则 grid 项的内容最小宽度（如 pre 的最长行）会把轨道撑破面板背景 */}
      <div className="min-w-0">{children}</div>
      {footer && <DialogFooter>{footer}</DialogFooter>}
    </DialogContent>
  </RadixDialog>
)

export default Dialog
