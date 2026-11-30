import type { ButtonHTMLAttributes, InputHTMLAttributes, ReactNode, TextareaHTMLAttributes } from 'react'
import { useId } from 'react'
import type { AnalysisStatus, IssueSource, Severity } from '../api/types'
import { SEVERITY_LABEL, STATUS_LABEL } from '../lib/format'
import { SEV_CLASS, cx } from '../lib/styles'

type Variant = 'primary' | 'secondary' | 'danger' | 'ghost'

export function Button({
  variant = 'secondary',
  size = 'md',
  className,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: 'sm' | 'md' }) {
  return (
    <button
      type="button"
      {...props}
      className={cx(
        'inline-flex items-center justify-center gap-1.5 rounded-xs border whitespace-nowrap transition-colors disabled:opacity-50',
        size === 'sm' ? 'h-7 px-2.5 text-xs' : 'h-8 px-3',
        variant === 'primary' && 'border-ink bg-ink text-onink hover:opacity-90',
        variant === 'secondary' && 'border-line bg-panel text-text hover:bg-subtle',
        variant === 'danger' && 'border-line bg-panel text-crit hover:bg-crit-bg',
        variant === 'ghost' && 'border-transparent bg-transparent text-muted hover:bg-subtle hover:text-text',
        className,
      )}
    />
  )
}

export function Field({
  label,
  error,
  hint,
  className,
  ...props
}: InputHTMLAttributes<HTMLInputElement> & { label: string; error?: string | null; hint?: string }) {
  const id = useId()
  return (
    <div className={cx('flex flex-col gap-1', className)}>
      <label htmlFor={id} className="text-xs font-semibold text-muted">
        {label}
      </label>
      <input
        id={id}
        aria-invalid={!!error}
        aria-describedby={error ? `${id}-err` : hint ? `${id}-hint` : undefined}
        {...props}
        className={cx('h-9 rounded-xs border bg-bg px-2.5 text-text placeholder:text-muted', error ? 'border-crit' : 'border-line')}
      />
      {error ? (
        <span id={`${id}-err`} role="alert" className="text-xs text-crit">
          {error}
        </span>
      ) : hint ? (
        <span id={`${id}-hint`} className="text-xs text-muted">
          {hint}
        </span>
      ) : null}
    </div>
  )
}

export function TextArea({ label, ...props }: TextareaHTMLAttributes<HTMLTextAreaElement> & { label: string }) {
  const id = useId()
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-xs font-semibold text-muted">
        {label}
      </label>
      <textarea id={id} {...props} className="min-h-16 rounded-xs border border-line bg-bg px-2.5 py-2 text-text placeholder:text-muted" />
    </div>
  )
}

export function SeverityBadge({ severity }: { severity: Severity }) {
  return <span className={cx('px-1.5 py-px font-mono text-[11px] font-semibold uppercase', SEV_CLASS[severity])}>{SEVERITY_LABEL[severity]}</span>
}

export function Tag({ children }: { children: ReactNode }) {
  return <span className="border border-line px-1.5 py-px font-mono text-[11px] text-muted">{children}</span>
}

export function SourceTag({ source }: { source: IssueSource }) {
  return <Tag>{source === 'semgrep' ? 'semgrep' : 'llm'}</Tag>
}

export function StatusBadge({ status }: { status: AnalysisStatus }) {
  const cls =
    status === 'COMPLETED'
      ? 'bg-ok-bg text-ok'
      : status === 'FAILED'
        ? 'bg-crit-bg text-crit'
        : status === 'CANCELLED'
          ? 'bg-subtle text-muted'
          : 'bg-low-bg text-low'
  return (
    <span title={STATUS_LABEL[status]} className={cx('px-1.5 py-px font-mono text-[11px] font-semibold', cls)}>
      {status}
    </span>
  )
}

export function Panel({ className, children }: { className?: string; children: ReactNode }) {
  return <section className={cx('border border-line bg-panel', className)}>{children}</section>
}

export function Loading({ label = '불러오는 중' }: { label?: string }) {
  return (
    <div role="status" className="px-4 py-8 text-center text-muted">
      {label}…
    </div>
  )
}

export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const msg = error instanceof Error ? error.message : '알 수 없는 오류가 발생했습니다.'
  return (
    <div role="alert" className="flex flex-col items-center gap-3 px-4 py-8 text-center">
      <span className="text-crit">{msg}</span>
      {onRetry && (
        <Button size="sm" onClick={onRetry}>
          다시 시도
        </Button>
      )}
    </div>
  )
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-2 px-4 py-10 text-center">
      <span className="font-medium">{title}</span>
      {children && <div className="text-muted">{children}</div>}
    </div>
  )
}

export function Logo() {
  return (
    <span className="flex items-center gap-2 font-mono text-sm font-semibold tracking-tight">
      <svg aria-hidden="true" width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5">
        <path d="M8 1.5 2.5 3.5v4c0 3.2 2.3 5.8 5.5 7 3.2-1.2 5.5-3.8 5.5-7v-4z" />
        <path d="m5.5 8 1.8 1.8L10.8 6.3" />
      </svg>
      codeguard
    </span>
  )
}
