import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react'
import {
  ArrowDownToLine,
  Check,
  FilePlus2,
  FileText,
  MoreHorizontal,
  Search,
  ShieldAlert,
  UserRoundCheck,
} from 'lucide-react'
import {
  claimsApi,
  documentsApi,
  policiesApi,
  usersApi,
} from '../api/endpoints'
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
  type Claim,
  type DocumentRecord,
  type PaginationMeta,
  type Policy,
  type User,
} from '../types/domain'

const EMPTY_META: PaginationMeta = { total: 0, page: 1, per_page: 20, pages: 0 }

function localDateTimeValue() {
  const date = new Date()
  date.setMinutes(date.getMinutes() - date.getTimezoneOffset())
  return date.toISOString().slice(0, 16)
}

export function ClaimsPage() {
  const { user } = useAuth()
  const [claims, setClaims] = useState<Claim[]>([])
  const [policies, setPolicies] = useState<Policy[]>([])
  const [agents, setAgents] = useState<User[]>([])
  const [meta, setMeta] = useState(EMPTY_META)
  const [page, setPage] = useState(1)
  const [reviewStatus, setReviewStatus] = useState('')
  const [search, setSearch] = useState('')
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [selected, setSelected] = useState<Claim | null>(null)
  const [documents, setDocuments] = useState<DocumentRecord[]>([])
  const [showSubmit, setShowSubmit] = useState(false)

  const loadClaims = useCallback(async () => {
    try {
      const result = await claimsApi.list({
        page,
        per_page: 20,
        review_status: reviewStatus || undefined,
      })
      setClaims(result.items)
      setMeta(result.meta)
      setError('')
    } catch (reason) {
      setError(getApiError(reason))
    } finally {
      setLoading(false)
    }
  }, [page, reviewStatus])

  useEffect(() => { void Promise.resolve().then(loadClaims) }, [loadClaims])

  useEffect(() => {
    if (user?.role !== 'CUSTOMER') return
    policiesApi.list({ page: 1, per_page: 100 })
      .then((result) => setPolicies(result.items.filter((policy) =>
        policy.status !== 'PENDING_PAYMENT' &&
        policy.start_date !== null && policy.end_date !== null,
      )))
      .catch((reason: unknown) => setError(getApiError(reason)))
  }, [user?.role])

  useEffect(() => {
    if (user?.role !== 'ADMIN') return
    usersApi.list({ role: 'AGENT', page: 1, per_page: 100 })
      .then((result) => setAgents(result.items.filter((agent) => agent.is_active)))
      .catch((reason: unknown) => setError(getApiError(reason)))
  }, [user?.role])

  useEffect(() => {
    if (!selected) return
    let active = true
    documentsApi.list({ claim_id: selected.id, page: 1, per_page: 100 })
      .then((result) => { if (active) setDocuments(result.items) })
      .catch((reason: unknown) => { if (active) setError(getApiError(reason)) })
    return () => { active = false }
  }, [selected])

  function openClaim(claim: Claim) {
    setDocuments([])
    setSelected(claim)
  }

  const filtered = useMemo(() => claims.filter((claim) =>
    `${claim.claim_number} ${claim.policy.policy_number} ${claim.customer.name} ${claim.customer.email}`
      .toLowerCase()
      .includes(search.toLowerCase()),
  ), [claims, search])

  async function submitClaim(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setError('')
    const form = new FormData(event.currentTarget)
    const localDateTime = String(form.get('incident_at'))
    try {
      const claim = await claimsApi.submit({
        policy_id: String(form.get('policy_id')),
        incident_at: new Date(localDateTime).toISOString(),
        claimed_amount: String(form.get('claimed_amount')),
        reason: String(form.get('reason')).trim(),
      })
      setShowSubmit(false)
      openClaim(claim)
      setNotice('Claim submitted. You can attach claim evidence from its detail view.')
      await loadClaims()
    } catch (reason) {
      setError(getApiError(reason))
    } finally {
      setBusy(false)
    }
  }

  async function updateClaim(
    claimId: string,
    body: Parameters<typeof claimsApi.adjudicate>[1],
    successMessage: string,
  ) {
    setBusy(true)
    setError('')
    try {
      const updated = await claimsApi.adjudicate(claimId, body)
      setSelected(updated)
      setNotice(successMessage)
      await loadClaims()
    } catch (reason) {
      setError(getApiError(reason))
    } finally {
      setBusy(false)
    }
  }

  async function reassignClaim(event: FormEvent<HTMLFormElement>, claim: Claim) {
    event.preventDefault()
    setBusy(true)
    setError('')
    const form = new FormData(event.currentTarget)
    try {
      const updated = await claimsApi.reassign(claim.id, String(form.get('assigned_agent_id')))
      setSelected(updated)
      setNotice('Claim assignment updated.')
      await loadClaims()
    } catch (reason) {
      setError(getApiError(reason))
    } finally {
      setBusy(false)
    }
  }

  async function uploadEvidence(claim: Claim, file: File | undefined) {
    if (!file) return
    setBusy(true)
    setError('')
    try {
      await documentsApi.upload({
        customer_id: claim.customer.id,
        claim_id: claim.id,
        document_type: 'CLAIM_EVIDENCE',
        file,
      })
      const result = await documentsApi.list({ claim_id: claim.id, page: 1, per_page: 100 })
      setDocuments(result.items)
      setNotice('Claim evidence uploaded securely.')
    } catch (reason) {
      setError(getApiError(reason))
    } finally {
      setBusy(false)
    }
  }

  async function downloadDocument(record: DocumentRecord) {
    setError('')
    try {
      const response = await documentsApi.download(record.id)
      const href = URL.createObjectURL(response.data)
      const anchor = document.createElement('a')
      anchor.href = href
      anchor.download = record.file_name
      anchor.click()
      URL.revokeObjectURL(href)
    } catch (reason) {
      setError(getApiError(reason))
    }
  }

  async function verifyEvidence(document: DocumentRecord, status: 'VERIFIED' | 'REJECTED') {
    setBusy(true)
    setError('')
    try {
      const updated = await documentsApi.verify(document.id, status)
      setDocuments((current) => current.map((item) => item.id === updated.id ? updated : item))
    } catch (reason) {
      setError(getApiError(reason))
    } finally {
      setBusy(false)
    }
  }

  const remainingCoverage = selected
    ? Number(selected.policy.remaining_coverage)
    : 0
  const maxApproval = selected
    ? Math.min(Number(selected.claimed_amount), remainingCoverage)
    : 0
  const canVerifyEvidence = user?.role === 'ADMIN' ||
    (user?.role === 'AGENT' && selected?.scope === 'portfolio')

  return (
    <div className="space-y-6">
      {error && <ErrorBanner message={error} onDismiss={() => setError('')} />}
      {notice && <div className="flex items-center justify-between gap-4 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800"><span>{notice}</span><button aria-label="Dismiss message" className="font-bold" onClick={() => setNotice('')} type="button">×</button></div>}
      <section className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
        <div><p className="text-sm text-slate-500">{user?.role === 'CUSTOMER' ? 'Submit an incident and follow each review milestone.' : 'Review, assign, and resolve claims across your authorized scope.'}</p><h2 className="mt-1 text-2xl font-bold text-slate-900">Claims workspace</h2></div>
        {user?.role === 'CUSTOMER' && <button className="btn-primary" disabled={!policies.length} onClick={() => setShowSubmit(true)} type="button"><FilePlus2 size={17} /> File a claim</button>}
      </section>
      {user?.role === 'AGENT' && <div className="flex items-start gap-3 rounded-xl border border-indigo-100 bg-indigo-50/70 px-4 py-3 text-sm text-indigo-900"><ShieldAlert className="mt-0.5 shrink-0" size={17} /><p>Claims assigned to you outside your customer portfolio include a limited customer summary and linked claim evidence only. KYC documents and full profile details remain private.</p></div>}

      <section className="panel overflow-hidden">
        <div className="flex flex-col gap-3 border-b border-slate-100 p-4 sm:flex-row sm:items-center sm:justify-between sm:px-5">
          <div className="relative w-full sm:max-w-sm"><Search className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" size={16} /><input className="field pl-9" onChange={(event) => setSearch(event.target.value)} placeholder="Search claim or policy" value={search} /></div>
          <select aria-label="Filter by claim status" className="field sm:w-56" onChange={(event) => { setLoading(true); setReviewStatus(event.target.value); setPage(1) }} value={reviewStatus}>
            <option value="">All review statuses</option>
            <option value="SUBMITTED">Submitted</option>
            <option value="UNDER_REVIEW">Under review</option>
            <option value="APPROVED">Approved</option>
            <option value="PARTIALLY_APPROVED">Partially approved</option>
            <option value="REJECTED">Rejected</option>
          </select>
        </div>
        {loading ? <LoadingState label="Loading claims" /> : filtered.length ? (
          <div className="mobile-scroll">
            <table className="w-full min-w-[850px]">
              <thead><tr><th className="table-head px-5 py-3">Claim</th><th className="table-head px-5 py-3">Customer</th><th className="table-head px-5 py-3">Incident</th><th className="table-head px-5 py-3">Amount</th><th className="table-head px-5 py-3">Assignment</th><th className="table-head px-5 py-3">Review status</th><th className="table-head px-5 py-3">Open</th></tr></thead>
              <tbody>{filtered.map((claim) => (
                <tr className="hover:bg-slate-50/70" key={claim.id}>
                  <td className="table-cell"><p className="font-semibold text-slate-800">{claim.claim_number}</p><p className="mt-1 text-xs text-slate-400">{claim.policy.policy_number}</p></td>
                  <td className="table-cell"><p className="font-medium text-slate-700">{claim.customer.name}</p><p className="mt-1 text-xs text-slate-400">{claim.scope === 'reassigned' ? 'Limited details' : claim.customer.email}</p></td>
                  <td className="table-cell">{formatDate(claim.incident_at)}</td>
                  <td className="table-cell font-medium">{formatInr(claim.claimed_amount)}</td>
                  <td className="table-cell"><StatusBadge value={claim.assignment_status} /></td>
                  <td className="table-cell"><StatusBadge value={claim.review_status} /></td>
                  <td className="table-cell"><button aria-label={`View ${claim.claim_number}`} className="rounded-lg p-2 text-indigo-700 hover:bg-indigo-50" onClick={() => openClaim(claim)} type="button"><MoreHorizontal size={19} /></button></td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        ) : <EmptyState detail={user?.role === 'CUSTOMER' ? 'Claims you file will be shown here.' : 'Try clearing the search or status filter.'} title="No claims found" />}
        {!loading && <PaginationControls meta={meta} onChange={(nextPage) => { setLoading(true); setPage(nextPage) }} />}
      </section>

      {showSubmit && (
        <Modal description="The incident timestamp is sent as an explicit UTC ISO-8601 value." onClose={() => setShowSubmit(false)} title="Submit a claim">
          <form className="space-y-4" onSubmit={(event) => void submitClaim(event)}>
            <Field label="Covered policy">
              <select className="field" defaultValue="" name="policy_id" required>
                <option disabled value="">Select an eligible policy</option>
                {policies.map((policy) => <option key={policy.id} value={policy.id}>{policy.policy_number} · {policy.policy_type} · {policy.effective_status}</option>)}
              </select>
            </Field>
            <Field label="Incident date and time">
              <input className="field" defaultValue={localDateTimeValue()} name="incident_at" required type="datetime-local" />
            </Field>
            <Field label="Claimed amount (INR)"><input className="field" min="0.01" name="claimed_amount" required step="0.01" type="number" /></Field>
            <Field label="Incident details"><textarea className="field min-h-28" maxLength={5000} name="reason" required rows={4} /></Field>
            <p className="rounded-xl bg-slate-50 px-4 py-3 text-xs leading-5 text-slate-500">The incident must fall inside the policy’s effective coverage period. Attach supporting evidence after submission.</p>
            <FormActions busy={busy} onCancel={() => setShowSubmit(false)} submitLabel="Submit claim" />
          </form>
        </Modal>
      )}

      {selected && (
        <Modal description={`${selected.claim_number} · ${selected.policy.policy_number}`} onClose={() => setSelected(null)} title="Claim details" wide>
          <div className="grid gap-6 lg:grid-cols-[.8fr_1.2fr]">
            <div className="space-y-4">
              <div className="rounded-2xl bg-slate-50 p-4">
                <div className="flex items-start justify-between gap-3"><div><p className="font-semibold text-slate-900">{selected.customer.name}</p><p className="mt-1 text-xs text-slate-500">{selected.customer.email}</p></div><StatusBadge value={selected.review_status} /></div>
                <dl className="mt-4 space-y-2 border-t border-slate-200 pt-4 text-sm">
                  <div className="flex justify-between gap-4"><dt className="text-slate-500">Claimed</dt><dd className="font-semibold">{formatInr(selected.claimed_amount)}</dd></div>
                  <div className="flex justify-between gap-4"><dt className="text-slate-500">Approved</dt><dd className="font-semibold">{selected.approved_amount ? formatInr(selected.approved_amount) : '—'}</dd></div>
                  <div className="flex justify-between gap-4"><dt className="text-slate-500">Remaining policy cover</dt><dd className="font-semibold">{formatInr(selected.policy.remaining_coverage)}</dd></div>
                  <div className="flex justify-between gap-4"><dt className="text-slate-500">Incident</dt><dd>{formatDate(selected.incident_at)}</dd></div>
                  <div className="flex justify-between gap-4"><dt className="text-slate-500">Assignment</dt><dd><StatusBadge value={selected.assignment_status} /></dd></div>
                </dl>
                <p className="mt-4 whitespace-pre-wrap border-t border-slate-200 pt-4 text-sm leading-6 text-slate-600">{selected.reason}</p>
                {selected.reviewer_remarks && <div className="mt-4 rounded-xl border border-indigo-100 bg-indigo-50 p-3"><p className="text-[11px] font-semibold uppercase tracking-wide text-indigo-600">Reviewer remarks</p><p className="mt-1 text-sm text-indigo-950">{selected.reviewer_remarks}</p></div>}
              </div>
              {selected.scope === 'reassigned' ? (
                <div className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs leading-5 text-amber-900">Reassigned claim scope: only the customer’s minimal contact summary and evidence linked to this claim are available. No date of birth, address, KYC status, or identity documents are exposed.</div>
              ) : (
                <div className="rounded-xl border border-slate-200 p-4">
                  <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Customer profile</p>
                  <p className="mt-2 text-sm text-slate-700">{selected.customer.phone || 'No phone on file'}</p>
                  <p className="mt-1 text-sm text-slate-500">KYC: <StatusBadge value={selected.customer.kyc_status} /></p>
                  {'address' in selected.customer && selected.customer.address && <p className="mt-2 text-sm text-slate-500">{selected.customer.address}</p>}
                </div>
              )}
              {user?.role === 'ADMIN' && (
                <form className="rounded-xl border border-slate-200 p-4" onSubmit={(event) => void reassignClaim(event, selected)}>
                  <Field label="Assign claim to agent">
                    <select className="field mt-1" defaultValue={selected.assigned_agent_id ?? ''} name="assigned_agent_id" required>
                      <option disabled value="">Choose an active Agent</option>
                      {agents.map((agent) => <option key={agent.id} value={agent.id}>{agent.name}</option>)}
                    </select>
                  </Field>
                  <button className="btn-secondary mt-3 w-full" disabled={busy || ['APPROVED', 'PARTIALLY_APPROVED', 'REJECTED'].includes(selected.review_status)} type="submit"><UserRoundCheck size={15} /> Update assignment</button>
                </form>
              )}
            </div>

            <div className="space-y-5">
              <section className="rounded-2xl border border-slate-200 p-4">
                <div className="flex items-center justify-between gap-3">
                  <div><h3 className="text-sm font-bold text-slate-900">Claim evidence</h3><p className="mt-1 text-xs text-slate-500">Documents linked to this claim only</p></div>
                  {user?.role === 'CUSTOMER' && <label className="btn-secondary !px-3 !py-2"><FilePlus2 size={15} /> Upload evidence<input accept=".pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg" className="sr-only" disabled={busy} onChange={(event) => void uploadEvidence(selected, event.target.files?.[0])} type="file" /></label>}
                </div>
                <div className="mt-4 space-y-2">
                  {documents.length ? documents.map((document) => (
                    <div className="flex items-center justify-between gap-3 rounded-xl bg-slate-50 p-3" key={document.id}>
                      <div className="flex min-w-0 items-center gap-2"><FileText className="shrink-0 text-slate-400" size={16} /><span className="min-w-0"><span className="block truncate text-sm font-medium text-slate-800">{document.file_name}</span><span className="mt-1 block text-xs text-slate-400">{document.document_type} · {(document.file_size_bytes / 1024).toFixed(0)} KB</span></span></div>
                      <div className="flex shrink-0 items-center gap-1"><StatusBadge value={document.verification_status} /><button aria-label="Download evidence" className="rounded-lg p-2 text-indigo-700 hover:bg-indigo-50" onClick={() => void downloadDocument(document)} type="button"><ArrowDownToLine size={16} /></button></div>
                      {canVerifyEvidence && document.verification_status === 'PENDING' && <div className="flex gap-1"><button className="rounded-lg p-2 text-emerald-700 hover:bg-emerald-50" disabled={busy} onClick={() => void verifyEvidence(document, 'VERIFIED')} title="Verify evidence" type="button"><Check size={15} /></button><button className="rounded-lg px-2 py-1 text-xs text-rose-700 hover:bg-rose-50" disabled={busy} onClick={() => void verifyEvidence(document, 'REJECTED')} type="button">Reject</button></div>}
                    </div>
                  )) : <p className="rounded-xl bg-slate-50 px-4 py-6 text-center text-sm text-slate-500">No claim evidence has been uploaded.</p>}
                </div>
              </section>

              {(user?.role === 'ADMIN' || user?.role === 'AGENT') && (
                <section className="rounded-2xl border border-slate-200 p-4">
                  <div className="mb-4"><h3 className="text-sm font-bold text-slate-900">Adjudication</h3><p className="mt-1 text-xs text-slate-500">Review in stages and keep the payout within remaining cover.</p></div>
                  {selected.review_status === 'SUBMITTED' ? (
                    <button className="btn-primary w-full" disabled={busy} onClick={() => void updateClaim(selected.id, { review_status: 'UNDER_REVIEW' }, 'Claim moved to under review.')} type="button">Start review</button>
                  ) : selected.review_status === 'UNDER_REVIEW' ? (
                    <DecisionForm
                      busy={busy}
                      maxApproval={maxApproval}
                      claimedAmount={Number(selected.claimed_amount)}
                      onSubmit={(event) => {
                        event.preventDefault()
                        const form = new FormData(event.currentTarget)
                        const decision = String(form.get('review_status')) as 'APPROVED' | 'PARTIALLY_APPROVED' | 'REJECTED'
                        const remarks = String(form.get('reviewer_remarks')).trim()
                        const amount = String(form.get('approved_amount') ?? '').trim()
                        void updateClaim(selected.id, {
                          review_status: decision,
                          reviewer_remarks: remarks,
                          ...(decision === 'PARTIALLY_APPROVED' && { approved_amount: amount }),
                          ...(decision === 'APPROVED' && { approved_amount: selected.claimed_amount }),
                          ...(decision === 'REJECTED' && { approved_amount: '0.00' }),
                        }, `Claim ${decision.toLowerCase().replaceAll('_', ' ')}.`)
                      }}
                    />
                  ) : <div className="rounded-xl bg-slate-50 p-4 text-sm text-slate-500">This claim has been resolved and cannot be adjudicated again.</div>}
                </section>
              )}
            </div>
          </div>
        </Modal>
      )}
    </div>
  )
}

function DecisionForm({
  busy,
  maxApproval,
  claimedAmount,
  onSubmit,
}: {
  busy: boolean
  maxApproval: number
  claimedAmount: number
  onSubmit: (event: FormEvent<HTMLFormElement>) => void
}) {
  const [decision, setDecision] = useState<'APPROVED' | 'PARTIALLY_APPROVED' | 'REJECTED'>(
    maxApproval <= 0
      ? 'REJECTED'
      : maxApproval < claimedAmount
        ? 'PARTIALLY_APPROVED'
        : 'APPROVED',
  )
  return (
    <form className="space-y-4" onSubmit={onSubmit}>
      <Field label="Decision">
        <select className="field" onChange={(event) => setDecision(event.target.value as typeof decision)} value={decision}>
          <option disabled={maxApproval <= 0} value="APPROVED">Approve full claimed amount</option>
          <option disabled={maxApproval <= 0} value="PARTIALLY_APPROVED">Partially approve</option>
          <option value="REJECTED">Reject claim</option>
        </select>
      </Field>
      {decision === 'PARTIALLY_APPROVED' && (
        <Field label="Approved amount (INR)" hint={`Maximum is the lower of claimed amount and remaining cover: ${formatInr(maxApproval)}.`}>
          <input className="field" max={maxApproval.toFixed(2)} min="0.01" name="approved_amount" required step="0.01" type="number" />
        </Field>
      )}
      <Field label="Reviewer remarks"><textarea className="field min-h-20" maxLength={5000} name="reviewer_remarks" required rows={3} /></Field>
      <div className="rounded-xl bg-indigo-50 px-4 py-3 text-xs leading-5 text-indigo-900">The server rechecks available coverage when saving the decision. For reassigned claims, this panel uses only the claim and policy summary provided for this assignment.</div>
      <div className="flex justify-end border-t border-slate-100 pt-4">
        <button className="btn-primary" disabled={busy} type="submit">{busy ? 'Saving…' : 'Record decision'}</button>
      </div>
    </form>
  )
}
