import { useCallback, useEffect, useState, type FormEvent } from 'react'
import {
  ArrowUpRight,
  CreditCard,
  FileDown,
  FileText,
  History,
  Plus,
  Printer,
  RefreshCw,
  Shield,
} from 'lucide-react'
import { customersApi, paymentsApi, policiesApi, productsApi } from '../api/endpoints'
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
import {
  formatDate,
  formatInr,
  type Customer,
  type PaginationMeta,
  type PaymentReceipt,
  type Policy,
  type PolicyEndorsement,
  type PolicyProduct,
} from '../types/domain'

const EMPTY_META: PaginationMeta = { total: 0, page: 1, per_page: 20, pages: 0 }

type PolicyAction =
  | { kind: 'payment'; policy: Policy }
  | { kind: 'cancel'; policy: Policy }
  | { kind: 'receipt'; receipt: PaymentReceipt; paymentId: string }

export function PoliciesPage() {
  const { user } = useAuth()
  const [policies, setPolicies] = useState<Policy[]>([])
  const [customers, setCustomers] = useState<Customer[]>([])
  const [products, setProducts] = useState<PolicyProduct[]>([])
  const [meta, setMeta] = useState(EMPTY_META)
  const [page, setPage] = useState(1)
  const [status, setStatus] = useState('')
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [issueOpen, setIssueOpen] = useState(false)
  const [action, setAction] = useState<PolicyAction | null>(null)
  const [endorsementPolicy, setEndorsementPolicy] = useState<Policy | null>(null)
  const [endorsements, setEndorsements] = useState<PolicyEndorsement[]>([])
  const [endorsementsLoading, setEndorsementsLoading] = useState(false)

  const loadPolicies = useCallback(async () => {
    try {
      const result = await policiesApi.list({
        page,
        per_page: 20,
        effective_status: status || undefined,
      })
      setPolicies(result.items)
      setMeta(result.meta)
      setError('')
    } catch (reason) {
      setError(getApiError(reason))
    } finally {
      setLoading(false)
    }
  }, [page, status])

  useEffect(() => { void Promise.resolve().then(loadPolicies) }, [loadPolicies])

  useEffect(() => {
    if (user?.role === 'CUSTOMER') return
    Promise.all([
      customersApi.list({ page: 1, per_page: 100 }),
      productsApi.list({ page: 1, per_page: 100 }),
    ])
      .then(([customerPage, productPage]) => {
        setCustomers(customerPage.items)
        setProducts(productPage.items.filter((product) => product.is_active))
      })
      .catch((reason: unknown) => setError(getApiError(reason)))
  }, [user?.role])

  async function issuePolicy(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setError('')
    const form = new FormData(event.currentTarget)
    const value = (key: string) => String(form.get(key) ?? '').trim()
    const isOverride = user?.role === 'ADMIN' && form.get('override') === 'on'
    const coverage = value('coverage_amount')
    const premium = value('premium_amount')
    const duration = value('duration_days')
    const overrideNotes = value('override_notes')
    if (isOverride && !coverage && !premium && !duration) {
      setError('Enter at least one policy term to apply an override.')
      setBusy(false)
      return
    }
    if (isOverride && !overrideNotes) {
      setError('Administrator term overrides require notes.')
      setBusy(false)
      return
    }
    try {
      await policiesApi.issue({
        customer_id: value('customer_id'),
        product_id: value('product_id'),
        ...(isOverride && {
          ...(coverage && { coverage_amount: coverage }),
          ...(premium && { premium_amount: premium }),
          ...(duration && { duration_days: Number(duration) }),
          override_notes: overrideNotes,
        }),
      })
      setIssueOpen(false)
      setNotice('Policy issued. Coverage begins after a successful mock payment.')
      await loadPolicies()
    } catch (reason) {
      setError(getApiError(reason))
    } finally {
      setBusy(false)
    }
  }

  async function executePayment(event: FormEvent<HTMLFormElement>, policy: Policy) {
    event.preventDefault()
    setBusy(true)
    setError('')
    const form = new FormData(event.currentTarget)
    const outcome = String(form.get('outcome')) as 'SUCCESS' | 'FAILED'
    try {
      const payment = await paymentsApi.execute(policy.id, outcome)
      setAction(null)
      if (payment.payment_status === 'PAID') {
        const receipt = await paymentsApi.receipt(payment.id)
        setAction({ kind: 'receipt', receipt, paymentId: payment.id })
        setNotice('Payment simulation succeeded. Policy coverage is now active.')
      } else {
        setNotice('Payment simulation returned FAILED. No coverage has started; you can retry.')
      }
      await loadPolicies()
    } catch (reason) {
      setError(getApiError(reason))
    } finally {
      setBusy(false)
    }
  }

  async function cancelPolicy(event: FormEvent<HTMLFormElement>, policy: Policy) {
    event.preventDefault()
    setBusy(true)
    setError('')
    const form = new FormData(event.currentTarget)
    try {
      await policiesApi.cancel(policy.id, String(form.get('cancellation_reason')).trim())
      setAction(null)
      setNotice(`Policy ${policy.policy_number} was cancelled.`)
      await loadPolicies()
    } catch (reason) {
      setError(getApiError(reason))
    } finally {
      setBusy(false)
    }
  }

  async function renewPolicy(policy: Policy) {
    setBusy(true)
    setError('')
    try {
      await policiesApi.renew(policy.id)
      setNotice('A renewal policy is ready for mock payment.')
      await loadPolicies()
    } catch (reason) {
      setError(getApiError(reason))
    } finally {
      setBusy(false)
    }
  }

  async function showEndorsements(policy: Policy) {
    setEndorsementPolicy(policy)
    setEndorsements([])
    setError('')
    setEndorsementsLoading(true)
    try {
      const result = await policiesApi.listEndorsements(policy.id)
      setEndorsements(
        result.items.sort(
          (left, right) =>
            new Date(left.effective_at).getTime() -
            new Date(right.effective_at).getTime(),
        ),
      )
    } catch (reason) {
      setError(getApiError(reason))
    } finally {
      setEndorsementsLoading(false)
    }
  }

  async function createEndorsement(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!endorsementPolicy) return
    const form = new FormData(event.currentTarget)
    const changeKind = String(form.get('change_kind'))
    const coverage = String(form.get('new_coverage_amount') ?? '').trim()
    const duration = String(form.get('new_duration_days') ?? '').trim()
    const endDate = String(form.get('new_end_date') ?? '').trim()
    const reason = String(form.get('reason') ?? '').trim()
    if (!coverage && !duration && !endDate) {
      setError('Enter at least one term to change.')
      return
    }
    if (changeKind === 'duration' && !duration) {
      setError('Enter the new policy duration.')
      return
    }
    if (changeKind === 'end_date' && !endDate) {
      setError('Enter the new coverage end date.')
      return
    }
    setBusy(true)
    setError('')
    try {
      await policiesApi.createEndorsement(endorsementPolicy.id, {
        ...(coverage && { new_coverage_amount: coverage }),
        ...(changeKind === 'duration' && {
          new_duration_days: Number(duration),
        }),
        ...(changeKind === 'end_date' && {
          new_end_date: new Date(endDate).toISOString(),
        }),
        reason,
      })
      setNotice(`Policy ${endorsementPolicy.policy_number} was endorsed.`)
      const updated = await policiesApi.listEndorsements(endorsementPolicy.id)
      setEndorsements(
        updated.items.sort(
          (left, right) =>
            new Date(left.effective_at).getTime() -
            new Date(right.effective_at).getTime(),
        ),
      )
      await loadPolicies()
    } catch (reasonValue) {
      setError(getApiError(reasonValue))
    } finally {
      setBusy(false)
    }
  }

  async function downloadCertificate(policy: Policy) {
    setError('')
    try {
      await policiesApi.downloadCertificatePdf(policy.id, policy.policy_number)
    } catch (reason) {
      setError(getApiError(reason))
    }
  }

  async function downloadReceipt(paymentId: string, transactionRef: string) {
    setError('')
    try {
      await paymentsApi.downloadReceiptPdf(paymentId, transactionRef)
    } catch (reason) {
      setError(getApiError(reason))
    }
  }

  const canIssue = user?.role === 'ADMIN' || user?.role === 'AGENT'

  return (
    <div className="space-y-6">
      {error && <ErrorBanner message={error} onDismiss={() => setError('')} />}
      {notice && <div className="flex items-center justify-between gap-4 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800"><span>{notice}</span><button aria-label="Dismiss message" className="font-bold" onClick={() => setNotice('')} type="button">×</button></div>}
      <section className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
        <div>
          <p className="text-sm text-slate-500">Track coverage, payments, renewals, and policy changes.</p>
          <h2 className="mt-1 text-2xl font-bold text-slate-900">Policy center</h2>
        </div>
        {canIssue && <button className="btn-primary" onClick={() => setIssueOpen(true)} type="button"><Plus size={17} /> Issue a policy</button>}
      </section>

      <section className="panel flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-center gap-3"><span className="grid size-10 place-items-center rounded-xl bg-indigo-50 text-indigo-700"><Shield size={18} /></span><div><p className="text-sm font-semibold text-slate-800">Policy lifecycle</p><p className="text-xs text-slate-500">Effective status reflects the active coverage dates.</p></div></div>
        <select aria-label="Filter by policy status" className="field sm:w-56" onChange={(event) => { setLoading(true); setStatus(event.target.value); setPage(1) }} value={status}>
          <option value="">All statuses</option>
          <option value="PENDING_PAYMENT">Pending payment</option>
          <option value="ACTIVE">Active</option>
          <option value="EXPIRED">Expired</option>
          <option value="CANCELLED">Cancelled</option>
        </select>
      </section>

      {loading ? <LoadingState label="Loading policies" /> : policies.length ? (
        <section className="panel overflow-hidden">
          <div className="mobile-scroll">
            <table className="w-full min-w-[1120px]">
              <thead><tr><th className="table-head px-5 py-3">Policy</th><th className="table-head px-5 py-3">Coverage / premium</th><th className="table-head px-5 py-3">Coverage period</th><th className="table-head px-5 py-3">Remaining cover</th><th className="table-head px-5 py-3">Status</th><th className="table-head px-5 py-3">Actions</th></tr></thead>
              <tbody>{policies.map((policy) => (
                <tr className="hover:bg-slate-50/70" key={policy.id}>
                  <td className="table-cell"><p className="font-semibold text-slate-800">{policy.policy_number}</p><p className="mt-1 text-xs text-slate-400">{policy.policy_type} · {policy.customer_id.slice(0, 8)}</p><p className="mt-1 text-xs font-medium text-indigo-600">Product version {policy.product_version_number}</p></td>
                  <td className="table-cell"><p className="font-medium text-slate-800">{formatInr(policy.coverage_amount)}</p><p className="mt-1 text-xs text-slate-400">Premium {formatInr(policy.premium_amount)}</p></td>
                  <td className="table-cell"><p>{formatDate(policy.start_date)} – {formatDate(policy.end_date)}</p><p className="mt-1 text-xs text-slate-400">{policy.duration_days} days</p></td>
                  <td className="table-cell font-medium">{formatInr(policy.remaining_coverage)}</td>
                  <td className="table-cell"><StatusBadge value={policy.effective_status} /></td>
                  <td className="table-cell"><div className="flex flex-wrap gap-2">
                    {policy.effective_status === 'PENDING_PAYMENT' && <button className="btn-primary !px-3 !py-2" onClick={() => setAction({ kind: 'payment', policy })} type="button"><CreditCard size={14} /> Pay</button>}
                    {policy.effective_status === 'EXPIRED' && <button className="btn-secondary !px-3 !py-2" disabled={busy} onClick={() => void renewPolicy(policy)} type="button"><RefreshCw size={14} /> Renew</button>}
                    {(user?.role === 'ADMIN' || user?.role === 'AGENT') && ['PENDING_PAYMENT', 'ACTIVE'].includes(policy.effective_status) && <button className="btn-secondary !px-3 !py-2 text-rose-700" onClick={() => setAction({ kind: 'cancel', policy })} type="button">Cancel</button>}
                    {policy.effective_status !== 'PENDING_PAYMENT' && <button className="btn-secondary !px-3 !py-2" onClick={() => void downloadCertificate(policy)} type="button"><FileDown size={14} /> Certificate</button>}
                    <button className="btn-secondary !px-3 !py-2" onClick={() => void showEndorsements(policy)} type="button"><History size={14} /> Endorsements</button>
                  </div></td>
                </tr>
              ))}</tbody>
            </table>
          </div>
          <PaginationControls meta={meta} onChange={(nextPage) => { setLoading(true); setPage(nextPage) }} />
        </section>
      ) : <section className="panel"><EmptyState detail={canIssue ? 'Issue a policy after the customer has verified KYC.' : 'Issued policies and their status will appear here.'} title="No policies in this view" /></section>}

      {issueOpen && (
        <Modal description="Issuance creates a pending policy. Successful mock payment starts coverage." onClose={() => setIssueOpen(false)} title="Issue a policy" wide>
          <form className="space-y-4" onSubmit={(event) => void issuePolicy(event)}>
            <Field label="Verified customer">
              <select className="field" defaultValue="" name="customer_id" required>
                <option disabled value="">Select a verified customer</option>
                {customers.filter((customer) => customer.kyc_status === 'VERIFIED').map((customer) => <option key={customer.id} value={customer.id}>{customer.name} · {customer.email}</option>)}
              </select>
            </Field>
            <Field label="Active product">
              <select className="field" defaultValue="" name="product_id" required>
                <option disabled value="">Select a product</option>
                {products.map((product) => <option key={product.id} value={product.id}>{product.name} · {formatInr(product.base_premium)} / {product.duration_days} days</option>)}
              </select>
            </Field>
            <p className="rounded-xl bg-indigo-50 px-4 py-3 text-xs leading-5 text-indigo-800">KYC must be verified before issuance. Policy terms are copied from the selected product.</p>
            {user?.role === 'ADMIN' && (
              <details className="rounded-xl border border-slate-200 p-4">
                <summary className="cursor-pointer text-sm font-semibold text-slate-700">Administrator term override</summary>
                <div className="mt-4 space-y-4">
                  <p className="text-xs text-slate-500">All override values require a reason and are recorded in the audit trail.</p>
                  <div className="grid gap-4 sm:grid-cols-3">
                    <Field label="Coverage (INR)"><input className="field" min="0.01" name="coverage_amount" step="0.01" type="number" /></Field>
                    <Field label="Premium (INR)"><input className="field" min="0.01" name="premium_amount" step="0.01" type="number" /></Field>
                    <Field label="Duration (days)"><input className="field" min="1" name="duration_days" type="number" /></Field>
                  </div>
                  <Field label="Override notes"><textarea className="field min-h-20" name="override_notes" rows={2} /></Field>
                  <p className="text-xs text-slate-400">Leave all override fields empty to use product defaults. If any value is entered, provide non-empty notes.</p>
                </div>
              </details>
            )}
            {user?.role === 'ADMIN' && (
              <label className="flex items-center gap-2 text-sm text-slate-600"><input name="override" type="checkbox" /> Apply administrator term overrides</label>
            )}
            <FormActions busy={busy} onCancel={() => setIssueOpen(false)} submitLabel="Issue policy" />
          </form>
        </Modal>
      )}

      {action?.kind === 'payment' && (
        <Modal description="Demo simulation only — no real payment gateway is contacted." onClose={() => setAction(null)} title={`Payment · ${action.policy.policy_number}`}>
          <div className="mb-5 rounded-2xl bg-slate-50 p-4"><p className="text-sm text-slate-500">Premium due</p><p className="mt-1 text-2xl font-bold text-slate-900">{formatInr(action.policy.premium_amount)}</p><p className="mt-2 text-xs text-slate-500">A successful result activates coverage. A failed result can be retried.</p></div>
          <form className="space-y-4" onSubmit={(event) => void executePayment(event, action.policy)}>
            <Field label="Mock outcome">
              <select className="field" defaultValue="SUCCESS" name="outcome"><option value="SUCCESS">SUCCESS · record paid</option><option value="FAILED">FAILED · simulate decline</option></select>
            </Field>
            <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs leading-5 text-amber-900">This is a non-production payment simulation and does not charge a card or bank account.</div>
            <FormActions busy={busy} onCancel={() => setAction(null)} submitLabel="Run simulation" />
          </form>
        </Modal>
      )}

      {action?.kind === 'cancel' && (
        <Modal description="Cancellation is recorded in the policy history." onClose={() => setAction(null)} title={`Cancel ${action.policy.policy_number}`}>
          <form className="space-y-4" onSubmit={(event) => void cancelPolicy(event, action.policy)}>
            <Field label="Cancellation reason"><textarea className="field min-h-24" maxLength={1000} name="cancellation_reason" required /></Field>
            <FormActions busy={busy} onCancel={() => setAction(null)} submitLabel="Confirm cancellation" />
          </form>
        </Modal>
      )}

      {action?.kind === 'receipt' && (
        <Modal description="Payment receipt · INR" onClose={() => setAction(null)} printable title="Payment received">
          <div className="rounded-2xl border border-slate-200 bg-slate-50 p-5">
            <div className="mb-4 flex items-center gap-3"><span className="grid size-10 place-items-center rounded-xl bg-emerald-100 text-emerald-700"><FileText size={18} /></span><div><p className="font-bold text-slate-900">{action.receipt.policy_number}</p><p className="text-xs text-slate-500">{action.receipt.policy_type} policy</p></div></div>
            <div className="space-y-3 border-t border-dashed border-slate-300 pt-4 text-sm">
              <div className="flex justify-between"><span className="text-slate-500">Amount paid</span><strong>{formatInr(action.receipt.amount)}</strong></div>
              <div className="flex justify-between"><span className="text-slate-500">Transaction</span><span className="font-mono text-xs">{action.receipt.transaction_ref}</span></div>
              <div className="flex justify-between"><span className="text-slate-500">Payment date</span><span>{formatDate(action.receipt.payment_date)}</span></div>
              <div className="flex justify-between"><span className="text-slate-500">Customer</span><span>{action.receipt.customer_name}</span></div>
            </div>
          </div>
          <details className="mt-4 rounded-xl border border-slate-200 p-3">
            <summary className="cursor-pointer text-xs font-semibold text-slate-600">View receipt JSON</summary>
            <pre className="mt-3 overflow-x-auto rounded-lg bg-slate-950 p-3 text-xs leading-5 text-emerald-100">{JSON.stringify(action.receipt, null, 2)}</pre>
          </details>
          <div className="mt-5 flex justify-end gap-2"><button className="btn-secondary" onClick={() => window.print()} type="button"><Printer size={15} /> Print</button><button className="btn-primary" onClick={() => setAction(null)} type="button">Done <ArrowUpRight size={15} /></button></div>
          <div className="mt-3 flex justify-end"><button className="btn-secondary" onClick={() => void downloadReceipt(action.paymentId, action.receipt.transaction_ref)} type="button"><FileDown size={15} /> Download Receipt PDF</button></div>
        </Modal>
      )}
      {endorsementPolicy && (
        <Modal
          description={`${endorsementPolicy.policy_number} · current product version ${endorsementPolicy.product_version_number}`}
          onClose={() => setEndorsementPolicy(null)}
          title="Policy endorsements"
          wide
        >
          {error && <ErrorBanner message={error} onDismiss={() => setError('')} />}
          {user?.role === 'ADMIN' && endorsementPolicy.effective_status === 'ACTIVE' && (
            <form className="mb-6 space-y-4 rounded-2xl border border-indigo-100 bg-indigo-50/50 p-4" onSubmit={(event) => void createEndorsement(event)}>
              <h3 className="font-semibold text-slate-900">Create an endorsement</h3>
              <div className="grid gap-4 sm:grid-cols-2">
                <Field label="New coverage amount (optional)">
                  <input className="field" min="0.01" name="new_coverage_amount" step="0.01" type="number" />
                </Field>
                <Field label="Term change">
                  <select className="field" defaultValue="none" name="change_kind">
                    <option value="none">No duration change</option>
                    <option value="duration">Extend duration</option>
                    <option value="end_date">Set end date</option>
                  </select>
                </Field>
              </div>
              <div className="grid gap-4 sm:grid-cols-2">
                <Field label="New duration (days)">
                  <input className="field" min={endorsementPolicy.duration_days + 1} name="new_duration_days" type="number" />
                </Field>
                <Field label="New end date (your local time)">
                  <input className="field" name="new_end_date" type="datetime-local" />
                </Field>
              </div>
              <Field label="Reason">
                <textarea className="field min-h-20" maxLength={1000} name="reason" required rows={2} />
              </Field>
              <p className="text-xs text-slate-500">The server validates approved-claim exposure. Endorsements do not create or alter payments.</p>
              <div className="flex justify-end">
                <button className="btn-primary" disabled={busy} type="submit">{busy ? 'Saving…' : 'Apply endorsement'}</button>
              </div>
            </form>
          )}
          {endorsementsLoading ? (
            <LoadingState label="Loading endorsement history" />
          ) : endorsements.length ? (
            <div className="space-y-3">
              {endorsements.map((endorsement) => (
                <article className="rounded-xl border border-slate-200 p-4" key={endorsement.id}>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div><p className="font-semibold text-slate-900">{endorsement.endorsement_number}</p><p className="mt-1 text-xs text-slate-500">{endorsement.endorsement_type} · effective {formatDate(endorsement.effective_at)}</p></div>
                    <span className="text-xs text-slate-400">Created {formatDate(endorsement.created_at)}</span>
                  </div>
                  <div className="mt-3 grid gap-3 sm:grid-cols-2">
                    <div className="rounded-lg bg-slate-50 p-3 text-xs"><p className="mb-2 font-semibold text-slate-600">Previous terms</p><p>Coverage {formatInr(endorsement.previous_terms.coverage_amount)}</p><p>End {formatDate(endorsement.previous_terms.end_date)} · {endorsement.previous_terms.duration_days} days</p></div>
                    <div className="rounded-lg bg-indigo-50/70 p-3 text-xs"><p className="mb-2 font-semibold text-indigo-700">New terms</p><p>Coverage {formatInr(endorsement.new_terms.coverage_amount)}</p><p>End {formatDate(endorsement.new_terms.end_date)} · {endorsement.new_terms.duration_days} days</p></div>
                  </div>
                  <p className="mt-3 text-sm text-slate-600"><strong>Reason:</strong> {endorsement.reason}</p>
                </article>
              ))}
            </div>
          ) : (
            <EmptyState detail="Changes to this policy will appear here." title="No endorsements recorded" />
          )}
        </Modal>
      )}
    </div>
  )
}
