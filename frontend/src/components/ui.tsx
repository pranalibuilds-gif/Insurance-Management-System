import { useEffect, type ReactNode } from 'react'
import { X } from 'lucide-react'
import type { PaginationMeta } from '../types/domain'

export function Modal({
  title,
  description,
  onClose,
  children,
  wide = false,
  printable = false,
}: {
  title: string
  description?: string
  onClose: () => void
  children: ReactNode
  wide?: boolean
  printable?: boolean
}) {
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  return (
    <div
      className={`modal-backdrop fixed inset-0 z-50 flex items-center justify-center p-4 ${printable ? 'printable-overlay' : ''}`}
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose()
      }}
    >
      <section
        aria-modal="true"
        aria-labelledby="modal-title"
        className={`max-h-[92vh] w-full overflow-y-auto rounded-3xl bg-white p-6 shadow-2xl ${wide ? 'max-w-3xl' : 'max-w-xl'} ${printable ? 'printable-modal' : ''}`}
        role="dialog"
      >
        <div className="mb-5 flex items-start justify-between gap-4">
          <div>
            <h2 className="text-xl font-bold text-slate-900" id="modal-title">
              {title}
            </h2>
            {description && (
              <p className="mt-1 text-sm text-slate-500">{description}</p>
            )}
          </div>
          <button
            aria-label="Close dialog"
            className="rounded-full p-2 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
            onClick={onClose}
            type="button"
          >
            <X size={18} />
          </button>
        </div>
        {children}
      </section>
    </div>
  )
}

export function Field({
  label,
  children,
  hint,
}: {
  label: string
  children: ReactNode
  hint?: string
}) {
  return (
    <label className="block">
      <span className="field-label">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-xs text-slate-400">{hint}</span>}
    </label>
  )
}

export function ErrorBanner({
  message,
  onDismiss,
}: {
  message: string
  onDismiss?: () => void
}) {
  return (
    <div
      className="fixed left-1/2 top-20 z-[60] flex w-[calc(100%-2rem)] max-w-xl -translate-x-1/2 items-start justify-between gap-4 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800 shadow-lg"
      role="alert"
    >
      <span>{message}</span>
      {onDismiss && (
        <button
          aria-label="Dismiss error"
          className="font-bold"
          onClick={onDismiss}
          type="button"
        >
          ×
        </button>
      )}
    </div>
  )
}

export function EmptyState({
  title,
  detail,
}: {
  title: string
  detail: string
}) {
  return (
    <div className="px-6 py-12 text-center">
      <div className="mx-auto mb-3 grid size-12 place-items-center rounded-2xl bg-slate-100 text-slate-500">
        <span className="text-lg">—</span>
      </div>
      <h3 className="font-semibold text-slate-800">{title}</h3>
      <p className="mt-1 text-sm text-slate-500">{detail}</p>
    </div>
  )
}

export function LoadingState({ label = 'Loading workspace' }: { label?: string }) {
  return (
    <div className="flex min-h-48 items-center justify-center gap-3 text-sm text-slate-500">
      <span className="size-5 animate-spin rounded-full border-2 border-indigo-200 border-t-indigo-600" />
      {label}
    </div>
  )
}

export function PaginationControls({
  meta,
  onChange,
}: {
  meta: PaginationMeta
  onChange: (page: number) => void
}) {
  if (meta.pages <= 1) return null
  return (
    <div className="flex items-center justify-between border-t border-slate-100 px-5 py-3 text-sm">
      <span className="text-slate-500">
        {meta.total} records · page {meta.page} of {meta.pages}
      </span>
      <div className="flex gap-2">
        <button
          className="btn-secondary !px-3 !py-1.5"
          disabled={meta.page <= 1}
          onClick={() => onChange(meta.page - 1)}
          type="button"
        >
          Previous
        </button>
        <button
          className="btn-secondary !px-3 !py-1.5"
          disabled={meta.page >= meta.pages}
          onClick={() => onChange(meta.page + 1)}
          type="button"
        >
          Next
        </button>
      </div>
    </div>
  )
}

const STATUS_TONES: Record<string, string> = {
  ACTIVE: 'bg-emerald-50 text-emerald-700 ring-emerald-600/15',
  VERIFIED: 'bg-emerald-50 text-emerald-700 ring-emerald-600/15',
  PAID: 'bg-emerald-50 text-emerald-700 ring-emerald-600/15',
  APPROVED: 'bg-emerald-50 text-emerald-700 ring-emerald-600/15',
  PARTIALLY_APPROVED: 'bg-amber-50 text-amber-700 ring-amber-600/15',
  PENDING: 'bg-amber-50 text-amber-700 ring-amber-600/15',
  PENDING_PAYMENT: 'bg-amber-50 text-amber-700 ring-amber-600/15',
  SUBMITTED: 'bg-blue-50 text-blue-700 ring-blue-600/15',
  UNDER_REVIEW: 'bg-blue-50 text-blue-700 ring-blue-600/15',
  ASSIGNED: 'bg-blue-50 text-blue-700 ring-blue-600/15',
  EXPIRED: 'bg-slate-100 text-slate-600 ring-slate-500/15',
  CANCELLED: 'bg-slate-100 text-slate-600 ring-slate-500/15',
  FAILED: 'bg-rose-50 text-rose-700 ring-rose-600/15',
  REJECTED: 'bg-rose-50 text-rose-700 ring-rose-600/15',
  UNASSIGNED: 'bg-slate-100 text-slate-600 ring-slate-500/15',
}

export function StatusBadge({ value }: { value: string }) {
  return (
    <span
      className={`inline-flex whitespace-nowrap rounded-full px-2.5 py-1 text-[11px] font-semibold ring-1 ring-inset ${STATUS_TONES[value] ?? 'bg-slate-100 text-slate-600 ring-slate-500/15'}`}
    >
      {value.replaceAll('_', ' ')}
    </span>
  )
}

export function FormActions({
  busy,
  onCancel,
  submitLabel,
}: {
  busy: boolean
  onCancel: () => void
  submitLabel: string
}) {
  return (
    <div className="flex justify-end gap-3 border-t border-slate-100 pt-4">
      <button className="btn-secondary" onClick={onCancel} type="button">
        Cancel
      </button>
      <button className="btn-primary" disabled={busy} type="submit">
        {busy ? 'Saving…' : submitLabel}
      </button>
    </div>
  )
}

