import { useCallback, useEffect, useState, type FormEvent } from 'react'
import {
  ArrowDownToLine,
  Check,
  Copy,
  FileImage,
  KeyRound,
  Plus,
  RefreshCw,
  Search,
  UserRound,
} from 'lucide-react'
import { Link } from 'react-router-dom'
import { customersApi, documentsApi, usersApi } from '../api/endpoints'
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
import { formatDate, type Customer, type DocumentRecord, type PaginationMeta, type User } from '../types/domain'

const EMPTY_META: PaginationMeta = { total: 0, page: 1, per_page: 20, pages: 0 }

function ActivationCodeModal({
  customer,
  code,
  onClose,
}: {
  customer: Customer
  code: string
  onClose: () => void
}) {
  const [copied, setCopied] = useState(false)
  async function copy() {
    try {
      await navigator.clipboard.writeText(code)
      setCopied(true)
    } catch {
      setCopied(false)
    }
  }
  return (
    <Modal
      description="This code is shown only once. Share it with the customer using your approved channel."
      onClose={onClose}
      title="Customer activation code"
    >
      <div className="rounded-2xl border border-amber-200 bg-amber-50 p-4">
        <p className="text-sm font-semibold text-amber-900">{customer.name}</p>
        <p className="mt-1 text-xs text-amber-800">{customer.email}</p>
      </div>
      <div className="mt-5">
        <label className="field-label" htmlFor="activation-code">One-time code</label>
        <div className="flex gap-2">
          <input className="field font-mono text-sm tracking-wider" id="activation-code" readOnly value={code} />
          <button className="btn-secondary shrink-0" onClick={() => void copy()} type="button">
            {copied ? <Check size={16} /> : <Copy size={16} />}{copied ? 'Copied' : 'Copy'}
          </button>
        </div>
      </div>
      <div className="mt-5 rounded-xl bg-slate-50 p-4 text-sm leading-6 text-slate-600">
        The code expires in 48 hours and can be used once. Ask the customer to finish setup on the{' '}
        <Link className="font-semibold text-indigo-700 underline" to="/activate">account activation page</Link>.
      </div>
      <div className="mt-5 flex justify-end">
        <button className="btn-primary" onClick={onClose} type="button">Done</button>
      </div>
    </Modal>
  )
}

export function CustomersPage() {
  const { user } = useAuth()
  const [customers, setCustomers] = useState<Customer[]>([])
  const [agents, setAgents] = useState<User[]>([])
  const [meta, setMeta] = useState(EMPTY_META)
  const [page, setPage] = useState(1)
  const [search, setSearch] = useState('')
  const [kycStatus, setKycStatus] = useState('')
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [showCreate, setShowCreate] = useState(false)
  const [selected, setSelected] = useState<Customer | null>(null)
  const [documents, setDocuments] = useState<DocumentRecord[]>([])
  const [activation, setActivation] = useState<{ customer: Customer; code: string } | null>(null)

  const loadCustomers = useCallback(async () => {
    try {
      const result = await customersApi.list({
        page,
        per_page: 20,
        search: search || undefined,
        kyc_status: kycStatus || undefined,
      })
      setCustomers(result.items)
      setMeta(result.meta)
      setError('')
    } catch (reason) {
      setError(getApiError(reason))
    } finally {
      setLoading(false)
    }
  }, [page, search, kycStatus])

  useEffect(() => {
    void Promise.resolve().then(loadCustomers)
  }, [loadCustomers])

  useEffect(() => {
    if (user?.role !== 'ADMIN') return
    usersApi.list({ role: 'AGENT', page: 1, per_page: 100 })
      .then((result) => setAgents(result.items.filter((agent) => agent.is_active)))
      .catch((reason: unknown) => setError(getApiError(reason)))
  }, [user?.role])

  useEffect(() => {
    if (!selected) return
    let active = true
    documentsApi.list({ customer_id: selected.id, document_type: 'KYC_ID', page: 1, per_page: 100 })
      .then((result) => {
        if (active) setDocuments(result.items)
      })
      .catch((reason: unknown) => {
        if (active) setError(getApiError(reason))
      })
    return () => { active = false }
  }, [selected])

  function openCustomer(customer: Customer) {
    setDocuments([])
    setSelected(customer)
  }

  async function createCustomer(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setError('')
    const form = new FormData(event.currentTarget)
    const value = (key: string) => String(form.get(key) ?? '').trim()
    try {
      const created = await customersApi.create({
        name: value('name'),
        email: value('email'),
        ...(value('dob') && { dob: value('dob') }),
        ...(value('phone') && { phone: value('phone') }),
        ...(value('address') && { address: value('address') }),
        ...(user?.role === 'ADMIN' && value('assigned_agent_id') && {
          assigned_agent_id: value('assigned_agent_id'),
        }),
      })
      setShowCreate(false)
      setActivation({ customer: created.customer, code: created.activation_code })
      await loadCustomers()
    } catch (reason) {
      setError(getApiError(reason))
    } finally {
      setBusy(false)
    }
  }

  async function refreshActivationCode(customer: Customer) {
    setBusy(true)
    setError('')
    try {
      const result = await customersApi.regenerateActivation(customer.id)
      setActivation({ customer: result.customer, code: result.activation_code })
    } catch (reason) {
      setError(getApiError(reason))
    } finally {
      setBusy(false)
    }
  }

  async function updateKyc(customer: Customer, status: 'VERIFIED' | 'REJECTED') {
    setBusy(true)
    setError('')
    try {
      const updated = await customersApi.update(customer.id, { kyc_status: status })
      setSelected(updated)
      setCustomers((current) => current.map((item) => item.id === updated.id ? updated : item))
    } catch (reason) {
      setError(getApiError(reason))
    } finally {
      setBusy(false)
    }
  }

  async function uploadKyc(customer: Customer, file: File | undefined) {
    if (!file) return
    setBusy(true)
    setError('')
    try {
      await documentsApi.upload({
        customer_id: customer.id,
        document_type: 'KYC_ID',
        file,
      })
      const result = await documentsApi.list({
        customer_id: customer.id,
        document_type: 'KYC_ID',
        page: 1,
        per_page: 100,
      })
      setDocuments(result.items)
    } catch (reason) {
      setError(getApiError(reason))
    } finally {
      setBusy(false)
    }
  }

  async function verifyKycDocument(document: DocumentRecord, status: 'VERIFIED' | 'REJECTED') {
    if (!selected) return
    setBusy(true)
    setError('')
    try {
      await documentsApi.verify(document.id, status)
      const profile = await customersApi.update(selected.id, {
        kyc_status: status === 'VERIFIED' ? 'VERIFIED' : 'REJECTED',
      })
      setSelected(profile)
      setCustomers((current) => current.map((item) => item.id === profile.id ? profile : item))
      const result = await documentsApi.list({
        customer_id: profile.id,
        document_type: 'KYC_ID',
        page: 1,
        per_page: 100,
      })
      setDocuments(result.items)
    } catch (reason) {
      setError(getApiError(reason))
    } finally {
      setBusy(false)
    }
  }

  async function downloadKycDocument(record: DocumentRecord) {
    setError('')
    try {
      const response = await documentsApi.download(record.id)
      const href = URL.createObjectURL(response.data)
      const anchor = window.document.createElement('a')
      anchor.href = href
      anchor.download = record.file_name
      anchor.click()
      URL.revokeObjectURL(href)
    } catch (reason) {
      setError(getApiError(reason))
    }
  }

  async function assignAgent(customer: Customer, assignedAgentId: string) {
    setBusy(true)
    setError('')
    try {
      const updated = await customersApi.update(customer.id, {
        assigned_agent_id: assignedAgentId || null,
      })
      setSelected(updated)
      setCustomers((current) => current.map((item) => item.id === updated.id ? updated : item))
    } catch (reason) {
      setError(getApiError(reason))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-6">
      {error && <ErrorBanner message={error} onDismiss={() => setError('')} />}
      <section className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
        <div>
          <p className="text-sm text-slate-500">Manage customer profiles, onboarding, and KYC status.</p>
          <h2 className="mt-1 text-2xl font-bold text-slate-900">Customer portfolio</h2>
        </div>
        <button className="btn-primary" onClick={() => setShowCreate(true)} type="button"><Plus size={17} /> Onboard customer</button>
      </section>

      <section className="panel overflow-hidden">
        <div className="flex flex-col gap-3 border-b border-slate-100 p-4 sm:flex-row sm:items-center sm:justify-between sm:px-5">
          <div className="relative w-full sm:max-w-sm">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" size={16} />
            <input className="field pl-9" onChange={(event) => { setLoading(true); setSearch(event.target.value); setPage(1) }} placeholder="Search name, email or phone" value={search} />
          </div>
          <select aria-label="Filter by KYC status" className="field sm:w-48" onChange={(event) => { setLoading(true); setKycStatus(event.target.value); setPage(1) }} value={kycStatus}>
            <option value="">All KYC statuses</option>
            <option value="PENDING">Pending</option>
            <option value="VERIFIED">Verified</option>
            <option value="REJECTED">Rejected</option>
          </select>
        </div>
        {loading ? <LoadingState label="Loading customer portfolio" /> : customers.length ? (
          <div className="mobile-scroll">
            <table className="w-full min-w-[760px]">
              <thead><tr><th className="table-head px-5 py-3">Customer</th><th className="table-head px-5 py-3">Contact</th><th className="table-head px-5 py-3">KYC</th><th className="table-head px-5 py-3">Account</th><th className="table-head px-5 py-3">Added</th><th className="table-head px-5 py-3">Actions</th></tr></thead>
              <tbody>{customers.map((customer) => (
                <tr className="hover:bg-slate-50/70" key={customer.id}>
                  <td className="table-cell"><button className="flex items-center gap-3 text-left" onClick={() => openCustomer(customer)} type="button"><span className="grid size-9 place-items-center rounded-xl bg-indigo-50 text-indigo-700"><UserRound size={17} /></span><span><span className="block font-semibold text-slate-800">{customer.name}</span><span className="mt-1 block text-xs text-slate-400">{customer.email}</span></span></button></td>
                  <td className="table-cell">{customer.phone || '—'}</td>
                  <td className="table-cell"><StatusBadge value={customer.kyc_status} /></td>
                  <td className="table-cell">{customer.user_id ? <StatusBadge value="ACTIVE" /> : <span className="text-xs text-slate-500">Awaiting activation</span>}</td>
                  <td className="table-cell text-slate-500">{formatDate(customer.created_at)}</td>
                  <td className="table-cell"><div className="flex items-center gap-2"><button className="btn-secondary !px-3 !py-2" onClick={() => openCustomer(customer)} type="button">View</button>{!customer.user_id && <button aria-label={`Regenerate activation code for ${customer.name}`} className="rounded-lg p-2 text-indigo-700 hover:bg-indigo-50" disabled={busy} onClick={() => void refreshActivationCode(customer)} title="Regenerate activation code" type="button"><RefreshCw size={16} /></button>}</div></td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        ) : <EmptyState detail="Try changing your search or KYC filter." title="No customers found" />}
        {!loading && <PaginationControls meta={meta} onChange={(nextPage) => { setLoading(true); setPage(nextPage) }} />}
      </section>

      {showCreate && (
        <Modal description="Create a customer profile and generate a one-time activation code." onClose={() => setShowCreate(false)} title="Onboard customer">
          <form className="space-y-4" onSubmit={(event) => void createCustomer(event)}>
            <Field label="Full name"><input className="field" maxLength={160} name="name" required /></Field>
            <Field label="Email address"><input className="field" name="email" required type="email" /></Field>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Date of birth"><input className="field" name="dob" type="date" /></Field>
              <Field label="Phone"><input className="field" maxLength={32} name="phone" /></Field>
            </div>
            <Field label="Address"><textarea className="field min-h-20" name="address" rows={2} /></Field>
            {user?.role === 'ADMIN' && (
              <Field label="Assigned agent">
                <select className="field" defaultValue="" name="assigned_agent_id">
                  <option value="">Unassigned</option>
                  {agents.map((agent) => <option key={agent.id} value={agent.id}>{agent.name} · {agent.email}</option>)}
                </select>
              </Field>
            )}
            <FormActions busy={busy} onCancel={() => setShowCreate(false)} submitLabel="Create profile" />
          </form>
        </Modal>
      )}

      {activation && <ActivationCodeModal code={activation.code} customer={activation.customer} onClose={() => setActivation(null)} />}

      {selected && (
        <Modal description="Profile, account activation, and KYC document review." onClose={() => setSelected(null)} title={selected.name} wide>
          <div className="grid gap-6 lg:grid-cols-[.8fr_1.2fr]">
            <div className="space-y-4">
              <div className="rounded-2xl bg-slate-50 p-4">
                <div className="flex items-start justify-between gap-3">
                  <div><p className="text-sm font-semibold text-slate-900">{selected.email}</p><p className="mt-1 text-xs text-slate-500">{selected.phone || 'No phone on file'}</p></div>
                  <StatusBadge value={selected.kyc_status} />
                </div>
                <p className="mt-3 text-sm text-slate-600">{selected.address || 'No address on file'}</p>
                <p className="mt-2 text-xs text-slate-400">Date of birth: {formatDate(selected.dob)}</p>
                <p className="mt-1 text-xs text-slate-400">Account: {selected.user_id ? 'Activated' : 'Not activated'}</p>
              </div>
              {user?.role === 'ADMIN' && (
                <Field label="Assigned agent">
                  <select className="field" disabled={busy} onChange={(event) => void assignAgent(selected, event.target.value)} value={selected.assigned_agent_id ?? ''}>
                    <option value="">Unassigned</option>
                    {agents.map((agent) => <option key={agent.id} value={agent.id}>{agent.name}</option>)}
                  </select>
                </Field>
              )}
              {!selected.user_id && (
                <button className="btn-secondary w-full" disabled={busy} onClick={() => void refreshActivationCode(selected)} type="button"><KeyRound size={16} /> Regenerate one-time activation code</button>
              )}
              <div className="flex flex-wrap gap-2">
                <button className="btn-secondary" disabled={busy || selected.kyc_status === 'VERIFIED'} onClick={() => void updateKyc(selected, 'VERIFIED')} type="button"><Check size={15} /> Mark KYC verified</button>
                <button className="btn-danger" disabled={busy || selected.kyc_status === 'REJECTED'} onClick={() => void updateKyc(selected, 'REJECTED')} type="button">Reject KYC</button>
              </div>
            </div>

            <div className="rounded-2xl border border-slate-200 p-4">
              <div className="flex items-center justify-between gap-3">
                <div><h3 className="text-sm font-bold text-slate-900">Identity documents</h3><p className="mt-1 text-xs text-slate-500">KYC_ID uploads for this customer</p></div>
                <label className="btn-secondary !px-3 !py-2">
                  <FileImage size={15} /> Upload
                  <input accept=".pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg" className="sr-only" disabled={busy} onChange={(event) => void uploadKyc(selected, event.target.files?.[0])} type="file" />
                </label>
              </div>
              <div className="mt-4 space-y-3">
                {documents.length ? documents.map((document) => (
                  <div className="rounded-xl border border-slate-100 p-3" key={document.id}>
                    <div className="flex items-center justify-between gap-3">
                      <div className="min-w-0"><p className="truncate text-sm font-medium text-slate-800">{document.file_name}</p><p className="mt-1 text-xs text-slate-400">{(document.file_size_bytes / 1024).toFixed(0)} KB · {formatDate(document.uploaded_at)}</p></div>
                    <div className="flex shrink-0 items-center gap-1"><StatusBadge value={document.verification_status} /><button aria-label={`Download ${document.file_name}`} className="rounded-lg p-2 text-indigo-700 hover:bg-indigo-50" onClick={() => void downloadKycDocument(document)} type="button"><ArrowDownToLine size={15} /></button></div>
                    </div>
                    {document.verification_status === 'PENDING' && <div className="mt-3 flex gap-2"><button className="btn-primary !px-3 !py-2" disabled={busy} onClick={() => void verifyKycDocument(document, 'VERIFIED')} type="button">Verify &amp; approve KYC</button><button className="btn-danger !px-3 !py-2" disabled={busy} onClick={() => void verifyKycDocument(document, 'REJECTED')} type="button">Reject</button></div>}
                  </div>
                )) : <p className="rounded-xl bg-slate-50 px-4 py-6 text-center text-sm text-slate-500">No identity documents have been uploaded.</p>}
              </div>
              <p className="mt-4 text-xs leading-5 text-slate-400">Policy issuance is available only when the customer’s KYC status is verified.</p>
            </div>
          </div>
        </Modal>
      )}
    </div>
  )
}
