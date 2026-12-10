// Small house primitives (shadcn-style, on Radix where behavior matters). Severity is never
// color-only: every badge pairs an icon with a text label.
import * as Dialog from '@radix-ui/react-dialog'
import { CircleAlert, Info, OctagonAlert, TriangleAlert, X } from 'lucide-react'
import type { ButtonHTMLAttributes, ReactNode } from 'react'
import type { Severity } from '../../lib/api/client'
import { describeError } from '../../lib/errors'

export const cx = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(' ')

type Variant = 'default' | 'primary' | 'ghost' | 'danger'
export function Button({
  variant = 'default',
  className,
  ...p
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant }) {
  return (
    <button
      type="button"
      {...p}
      className={cx(
        'inline-flex items-center justify-center gap-1.5 rounded-[var(--radius-panel)] border px-2.5 py-1.5 text-sm font-semibold disabled:cursor-not-allowed disabled:opacity-45',
        variant === 'primary' && 'border-primary bg-primary text-shell hover:brightness-110',
        variant === 'default' && 'border-edge bg-panel-2 text-text hover:border-muted',
        variant === 'ghost' && 'border-transparent text-muted hover:text-text',
        variant === 'danger' && 'border-sev-high text-sev-high hover:bg-sev-high/10',
        className,
      )}
    />
  )
}

export function Panel({ title, actions, children, className }: { title?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={cx('flex min-w-0 flex-col rounded-[var(--radius-panel)] border border-line bg-panel', className)}>
      {(title || actions) && (
        <header className="flex items-center gap-2 border-b border-line px-3 py-2">
          {title && <h2 className="font-display text-lg font-semibold text-text">{title}</h2>}
          <div className="ml-auto flex items-center gap-2">{actions}</div>
        </header>
      )}
      {children}
    </section>
  )
}

// HIGH and CRITICAL share the red, so the shape and the word carry the difference:
// octagon = critical, triangle = high, circle = medium, i = info.
const SEV: Record<Severity, { cls: string; shape: string; Icon: typeof Info }> = {
  INFO: { cls: 'text-sev-info border-sev-info', shape: 'info', Icon: Info },
  MEDIUM: { cls: 'text-sev-warn border-sev-warn', shape: 'circle', Icon: CircleAlert },
  HIGH: { cls: 'text-sev-high border-sev-high', shape: 'triangle', Icon: TriangleAlert },
  CRITICAL: { cls: 'text-sev-high border-sev-high bg-sev-high/10', shape: 'octagon', Icon: OctagonAlert },
}

const SEV_WORD: Record<Severity, string> = { INFO: 'Info', MEDIUM: 'Medium', HIGH: 'High', CRITICAL: 'Critical' }

export function SeverityBadge({ severity }: { severity: Severity }) {
  const { cls, shape, Icon } = SEV[severity]
  return (
    <span data-shape={shape} className={cx('inline-flex items-center gap-1 rounded-[var(--radius-panel)] border px-1.5 py-0.5 text-xs font-semibold', cls)}>
      <Icon aria-hidden size={13} />
      {SEV_WORD[severity]}
    </span>
  )
}

export function Tag({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <span className={cx('inline-flex items-center gap-1 rounded-[var(--radius-panel)] border border-line bg-panel-2 px-1.5 py-0.5 text-xs text-muted', className)}>
      {children}
    </span>
  )
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-1 px-4 py-8 text-center text-muted">
      <p className="text-sm font-semibold text-text">{title}</p>
      {children && <div className="text-sm">{children}</div>}
    </div>
  )
}

export function ErrorNote({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const { message, detail } = describeError(error)
  return (
    <div role="alert" className="rounded-[var(--radius-panel)] border border-sev-high px-3 py-2 text-sm">
      <div className="flex items-start gap-2">
        <TriangleAlert aria-hidden size={15} className="mt-0.5 shrink-0 text-sev-high" />
        <span className="flex-1">{message}</span>
        {onRetry && (
          <Button variant="default" className="!py-0.5" onClick={onRetry}>
            Try again
          </Button>
        )}
      </div>
      {detail && (
        <details className="mt-1 pl-6 text-xs text-muted">
          <summary className="cursor-pointer">Technical details</summary>
          <p className="mt-1 break-all">{detail}</p>
        </details>
      )}
    </div>
  )
}

export function Skeleton({ className }: { className?: string }) {
  return <div aria-hidden className={cx('animate-pulse rounded bg-panel-2', className)} />
}

/** Bottom sheet on phones, right-side panel from 640 px. Radix handles focus trap, Esc and aria. */
export function Drawer({ open, onClose, title, children }: { open: boolean; onClose: () => void; title: ReactNode; children: ReactNode }) {
  return (
    <Dialog.Root open={open} onOpenChange={(o) => !o && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-black/50" />
        <Dialog.Content className="fixed inset-x-0 bottom-0 z-50 flex max-h-[92vh] w-full flex-col border-t border-edge bg-panel focus:outline-none sm:inset-y-0 sm:right-0 sm:left-auto sm:max-h-none sm:max-w-xl sm:border-t-0 sm:border-l">
          <header className="flex items-center gap-2 border-b border-line px-4 py-3">
            <Dialog.Title className="font-display text-lg font-semibold">{title}</Dialog.Title>
            <Dialog.Description className="sr-only">Detail and evidence</Dialog.Description>
            <Dialog.Close asChild>
              <Button variant="ghost" className="ml-auto" aria-label="Close">
                <X size={16} aria-hidden />
              </Button>
            </Dialog.Close>
          </header>
          <div className="min-h-0 flex-1 overflow-y-auto p-4">{children}</div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}

export function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="flex flex-col gap-1 text-xs text-muted">
      {label}
      {children}
    </label>
  )
}

export const inputCls =
  'rounded-[var(--radius-panel)] border border-edge bg-panel-2 px-2 py-1.5 text-sm text-text placeholder:text-muted'
