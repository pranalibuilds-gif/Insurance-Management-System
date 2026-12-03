import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { ChevronDown, ChevronUp, Plus, Search, ShieldCheck, UserCog } from 'lucide-react'
import { auditApi, usersApi } from '../api/endpoints'
import { getApiError } from '../api/client'
import { useAuth } from '../context/useAuth'
import {
  EmptyState,
  ErrorBanner,
  Field,
  FormActions,
  LoadingState,
  Modal,
  PaginationControls,
  StatusBadge,
} from '../components/ui'
import { formatDate, type AuditLog, type PaginationMeta, type User } from '../types/domain'

const EMPTY_META: PaginationMeta = { total: 0, page: 1, per_page: 20, pages: 0 }

export function UsersPage() {
  const { user: actor } = useAuth()
  const [users, setUsers] = useState<User[]>([])
  const [meta, setMeta] = useState(EMPTY_META)
  const [page, setPage] = useState(1)
  const [role, setRole] = useState('')
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [createOpen, setCreateOpen] = useState(false)

  const load = useCallback(async () => {
    try {
      const result = await usersApi.list({
        page,
        per_page: 20,
        role: role || undefined,
      })
      setUsers(result.items)
      setMeta(result.meta)
      setError('')
    } catch (reason) {
      setError(getApiError(reason))
    } finally {
      setLoading(false)
    }
  }, [page, role])

  useEffect(() => { void Promise.resolve().then(load) }, [load])

  async function createStaff(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setError('')
    const form = new FormData(event.currentTarget)
    try {
      await usersApi.create({
        name: String(form.get('name')).trim(),
        email: String(form.get('email')).trim(),
        password: String(form.get('password')),
        role: String(form.get('role')) as 'ADMIN' | 'AGENT',
      })
      setCreateOpen(false)
      setNotice('Staff account created and ready to sign in.')
      await load()
    } catch (reason) {
      setError(getApiError(reason))
    } finally {
      setBusy(false)
    }
  }

  async function toggleUser(target: User) {
    setBusy(true)
    setError('')
    try {
      const updated = await usersApi.setActive(target.id, !target.is_active)
      setUsers((current) => current.map((item) => item.id === updated.id ? updated : item))
      setNotice(`${target.name} is now ${updated.is_active ? 'active' : 'deactivated'}.`)
    } catch (reason) {
      setError(getApiError(reason))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-6">
      {error && <ErrorBanner message={error} onDismiss={() => setError('')} />}
      {notice && <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">{notice}</div>}
      <section className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
        <div><p className="text-sm text-slate-500">Control administrator and agent access to the platform.</p><h2 className="mt-1 text-2xl font-bold text-slate-900">Team access</h2></div>
        <button className="btn-primary" onClick={() => setCreateOpen(true)} type="button"><Plus size={17} /> Add staff member</button>
      </section>
      <section className="panel overflow-hidden">
        <div className="flex flex-col gap-3 border-b border-slate-100 p-4 sm:flex-row sm:items-center sm:justify-between sm:px-5">
          <div className="flex items-center gap-3"><span className="grid size-10 place-items-center rounded-xl bg-indigo-50 text-indigo-700"><UserCog size={18} /></span><div><p className="text-sm font-semibold text-slate-800">Staff accounts</p><p className="text-xs text-slate-500">Customers do not appear in this access list.</p></div></div>
          <select aria-label="Filter users by role" className="field sm:w-48" onChange={(event) => { setLoading(true); setRole(event.target.value); setPage(1) }} value={role}><option value="">All staff roles</option><option value="ADMIN">Administrators</option><option value="AGENT">Agents</option></select>
        </div>
        {loading ? <LoadingState label="Loading staff accounts" /> : users.length ? (
          <div className="mobile-scroll"><table className="w-full min-w-[700px]">
            <thead><tr><th className="table-head px-5 py-3">Team member</th><th className="table-head px-5 py-3">Role</th><th className="table-head px-5 py-3">Status</th><th className="table-head px-5 py-3">Created</th><th className="table-head px-5 py-3">Access</th></tr></thead>
            <tbody>{users.map((staff) => (
              <tr className="hover:bg-slate-50/70" key={staff.id}>
                <td className="table-cell"><p className="font-semibold text-slate-800">{staff.name}</p><p className="mt-1 text-xs text-slate-400">{staff.email}</p></td>
                <td className="table-cell"><StatusBadge value={staff.role} /></td>
                <td className="table-cell"><StatusBadge value={staff.is_active ? 'ACTIVE' : 'INACTIVE'} /></td>
                <td className="table-cell text-slate-500">{formatDate(staff.created_at)}</td>
                <td className="table-cell"><button className={staff.is_active ? 'btn-secondary !px-3 !py-2 text-rose-700' : 'btn-secondary !px-3 !py-2 text-emerald-700'} disabled={busy || (staff.id === actor?.id && staff.is_active)} onClick={() => void toggleUser(staff)} type="button">{staff.is_active ? 'Deactivate' : 'Activate'}</button>{staff.id === actor?.id && <span className="ml-2 text-[11px] text-slate-400">Current user</span>}</td>
              </tr>
            ))}</tbody>
          </table></div>
        ) : <EmptyState detail="Add an Agent or another Administrator to collaborate." title="No team members found" />}
        {!loading && <PaginationControls meta={meta} onChange={(nextPage) => { setLoading(true); setPage(nextPage) }} />}
      </section>
      {createOpen && (
        <Modal description="Staff accounts are created active and can sign in immediately." onClose={() => setCreateOpen(false)} title="Add team member">
          <form className="space-y-4" onSubmit={(event) => void createStaff(event)}>
            <Field label="Full name"><input className="field" maxLength={120} name="name" required /></Field>
            <Field label="Email address"><input className="field" name="email" required type="email" /></Field>
            <Field label="Temporary password" hint="At least 8 characters. Share using an approved secure channel."><input className="field" minLength={8} name="password" required type="password" /></Field>
            <Field label="Role"><select className="field" name="role"><option value="AGENT">Agent</option><option value="ADMIN">Administrator</option></select></Field>
            <FormActions busy={busy} onCancel={() => setCreateOpen(false)} submitLabel="Create account" />
          </form>
        </Modal>
      )}
    </div>
  )
}

export function AuditPage() {
  const [logs, setLogs] = useState<AuditLog[]>([])
  const [meta, setMeta] = useState(EMPTY_META)
  const [page, setPage] = useState(1)
  const [action, setAction] = useState('')
  const [entityType, setEntityType] = useState('')
  const [entityId, setEntityId] = useState('')
  const [actorUserId, setActorUserId] = useState('')
  const [fromDate, setFromDate] = useState('')
  const [toDate, setToDate] = useState('')
  const [expanded, setExpanded] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    try {
      const result = await auditApi.list({
        page,
        per_page: 20,
        action: action || undefined,
        entity_type: entityType || undefined,
        entity_id: entityId || undefined,
        actor_user_id: actorUserId || undefined,
        from_date: fromDate || undefined,
        to_date: toDate || undefined,
      })
      setLogs(result.items)
      setMeta(result.meta)
      setError('')
    } catch (reason) {
      setError(getApiError(reason))
    } finally {
      setLoading(false)
    }
  }, [page, action, entityType, entityId, actorUserId, fromDate, toDate])

  useEffect(() => { void Promise.resolve().then(load) }, [load])

  return (
    <div className="space-y-6">
      {error && <ErrorBanner message={error} onDismiss={() => setError('')} />}
      <section><p className="text-sm text-slate-500">Read-only activity history. Sensitive fields are redacted before display.</p><h2 className="mt-1 text-2xl font-bold text-slate-900">Audit trail</h2></section>
      <section className="panel grid gap-3 p-4 sm:grid-cols-2 xl:grid-cols-6">
        <Field label="Action"><div className="relative"><Search className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" size={15} /><input className="field pl-9" onChange={(event) => { setLoading(true); setAction(event.target.value); setPage(1) }} placeholder="e.g. CLAIM_SUBMITTED" value={action} /></div></Field>
        <Field label="Entity type"><input className="field" onChange={(event) => { setLoading(true); setEntityType(event.target.value); setPage(1) }} placeholder="Customer, Policy…" value={entityType} /></Field>
        <Field label="Entity ID"><input className="field font-mono text-xs" onChange={(event) => { setLoading(true); setEntityId(event.target.value); setPage(1) }} placeholder="UUID" value={entityId} /></Field>
        <Field label="Actor user ID"><input className="field font-mono text-xs" onChange={(event) => { setLoading(true); setActorUserId(event.target.value); setPage(1) }} placeholder="UUID" value={actorUserId} /></Field>
        <Field label="From date"><input className="field" onChange={(event) => { setLoading(true); setFromDate(event.target.value); setPage(1) }} type="date" value={fromDate} /></Field>
        <Field label="To date"><input className="field" onChange={(event) => { setLoading(true); setToDate(event.target.value); setPage(1) }} type="date" value={toDate} /></Field>
      </section>
      <section className="panel overflow-hidden">
        {loading ? <LoadingState label="Loading redacted audit history" /> : logs.length ? (
          <div className="divide-y divide-slate-100">
            {logs.map((log) => (
              <article key={log.id}>
                <button className="flex w-full flex-col gap-3 px-5 py-4 text-left transition hover:bg-slate-50 sm:flex-row sm:items-center sm:justify-between" onClick={() => setExpanded(expanded === log.id ? null : log.id)} type="button">
                  <div className="flex min-w-0 items-center gap-3"><span className="grid size-9 shrink-0 place-items-center rounded-xl bg-indigo-50 text-indigo-700"><ShieldCheck size={17} /></span><span className="min-w-0"><span className="block truncate text-sm font-semibold text-slate-800">{log.action}</span><span className="mt-1 block truncate text-xs text-slate-500">{log.entity_type} · {log.entity_id}</span></span></div>
                  <span className="flex items-center gap-4 pl-12 text-xs text-slate-500 sm:pl-0"><span>{log.actor_role ?? 'SYSTEM'} · {log.actor_user_id ? log.actor_user_id.slice(0, 8) : 'no actor'}</span><span>{formatDate(log.created_at)}</span>{expanded === log.id ? <ChevronUp size={16} /> : <ChevronDown size={16} />}</span>
                </button>
                {expanded === log.id && <pre className="mx-5 mb-4 overflow-x-auto rounded-xl bg-slate-950 p-4 text-xs leading-5 text-emerald-100">{JSON.stringify(log.changes, null, 2)}</pre>}
              </article>
            ))}
          </div>
        ) : <EmptyState detail="Try adjusting the audit filters." title="No audit events found" />}
        {!loading && <PaginationControls meta={meta} onChange={(nextPage) => { setLoading(true); setPage(nextPage) }} />}
      </section>
    </div>
  )
}
