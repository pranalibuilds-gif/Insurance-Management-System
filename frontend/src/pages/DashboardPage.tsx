import { useEffect, useMemo, useState } from 'react'
import {
  BarElement,
  CategoryScale,
  Chart as ChartJS,
  Legend,
  LinearScale,
  LineElement,
  PointElement,
  Tooltip,
  ArcElement,
} from 'chart.js'
import { Bar, Doughnut } from 'react-chartjs-2'
import {
  ArrowUpRight,
  BriefcaseBusiness,
  IndianRupee,
  Clock3,
  FileCheck2,
  FileDown,
  ShieldCheck,
  Users,
} from 'lucide-react'
import { Link } from 'react-router-dom'
import { claimsApi, customersApi, reportsApi, policiesApi } from '../api/endpoints'
import { getApiError } from '../api/client'
import { useAuth } from '../context/useAuth'
import {
  EmptyState,
  ErrorBanner,
  LoadingState,
  StatusBadge,
} from '../components/ui'
import {
  formatDate,
  formatInr,
  type Claim,
  type Customer,
  type DashboardSummary,
  type Policy,
} from '../types/domain'

ChartJS.register(
  CategoryScale,
  LinearScale,
  BarElement,
  PointElement,
  LineElement,
  ArcElement,
  Tooltip,
  Legend,
)

const POLICY_COLORS: Record<string, string> = {
  PENDING_PAYMENT: '#f59e0b',
  ACTIVE: '#10b981',
  EXPIRED: '#94a3b8',
  CANCELLED: '#cbd5e1',
}

const CLAIM_COLORS: Record<string, string> = {
  APPROVED: '#10b981',
  PARTIALLY_APPROVED: '#f59e0b',
  REJECTED: '#f43f5e',
  OPEN: '#6366f1',
}

function MetricCard({
  label,
  value,
  detail,
  icon: Icon,
  tint,
}: {
  label: string
  value: string
  detail: string
  icon: typeof Users
  tint: string
}) {
  return (
    <article className="panel p-5 sm:p-6">
      <div className="flex items-start justify-between">
        <div>
          <p className="text-sm font-medium text-slate-500">{label}</p>
          <p className="mt-3 text-2xl font-bold tracking-tight text-slate-900">{value}</p>
          <p className="mt-1.5 text-xs text-slate-400">{detail}</p>
        </div>
        <span className={`grid size-11 place-items-center rounded-2xl ${tint}`}>
          <Icon size={20} />
        </span>
      </div>
    </article>
  )
}

export function DashboardPage() {
  const { user } = useAuth()
  const [summary, setSummary] = useState<DashboardSummary | null>(null)
  const [customer, setCustomer] = useState<Customer | null>(null)
  const [policies, setPolicies] = useState<Policy[]>([])
  const [claims, setClaims] = useState<Claim[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [exportBusy, setExportBusy] = useState(false)
  const [paymentStatus, setPaymentStatus] = useState('')
  const [exportDates, setExportDates] = useState(() => {
    const toDate = new Date().toISOString().slice(0, 10)
    const [year, month, day] = toDate.split('-').map(Number)
    const from = new Date(Date.UTC(year, month - 1, day) - 30 * 86_400_000)
    return { fromDate: from.toISOString().slice(0, 10), toDate }
  })

  useEffect(() => {
    let active = true
    const load = async () => {
      try {
        if (user?.role === 'ADMIN' || user?.role === 'AGENT') {
          const result = await reportsApi.dashboard(6)
          if (active) {
            setSummary(result)
            setError('')
          }
        } else {
          const [profile, policyPage, claimPage] = await Promise.all([
            customersApi.me(),
            policiesApi.list({ page: 1, per_page: 100 }),
            claimsApi.list({ page: 1, per_page: 100 }),
          ])
          if (active) {
            setCustomer(profile)
            setPolicies(policyPage.items)
            setClaims(claimPage.items)
            setError('')
          }
        }
      } catch (reason) {
        if (active) setError(getApiError(reason))
      } finally {
        if (active) setLoading(false)
      }
    }
    void load()
    return () => {
      active = false
    }
  }, [user?.role])

  const monthlyChart = useMemo(() => {
    if (!summary) return null
    return {
      labels: summary.monthly_cash_collections.map((item) => {
        const [year, month] = item.month.split('-')
        return new Intl.DateTimeFormat('en-IN', {
          month: 'short',
          year: '2-digit',
          timeZone: 'UTC',
        }).format(new Date(Date.UTC(Number(year), Number(month) - 1, 1)))
      }),
      datasets: [
        {
          label: 'Cash received',
          data: summary.monthly_cash_collections.map((item) =>
            Number(item.collected_amount),
          ),
          backgroundColor: '#6366f1',
          hoverBackgroundColor: '#4f46e5',
          borderRadius: 7,
          maxBarThickness: 38,
        },
      ],
    }
  }, [summary])

  const claimsChart = useMemo(() => {
    if (!summary) return null
    return {
      labels: summary.claim_outcomes.map((item) =>
        item.status.replaceAll('_', ' '),
      ),
      datasets: [
        {
          data: summary.claim_outcomes.map((item) => item.count),
          backgroundColor: summary.claim_outcomes.map(
            (item) => CLAIM_COLORS[item.status],
          ),
          borderWidth: 0,
          hoverOffset: 5,
        },
      ],
    }
  }, [summary])

  async function exportReport(kind: 'payments' | 'claims') {
    const { fromDate, toDate } = exportDates
    const span = (Date.parse(`${toDate}T00:00:00Z`) - Date.parse(`${fromDate}T00:00:00Z`)) / 86_400_000
    if (!fromDate || !toDate || span < 0 || span > 366) {
      setError('Choose a valid date range of no more than 366 days.')
      return
    }
    setExportBusy(true)
    setError('')
    try {
      const params = {
        from_date: fromDate,
        to_date: toDate,
        ...(kind === 'payments' && paymentStatus && {
          payment_status: paymentStatus,
        }),
      }
      if (kind === 'payments') {
        await reportsApi.exportPaymentsCsv(params)
      } else {
        await reportsApi.exportClaimsCsv(params)
      }
    } catch (reason) {
      setError(getApiError(reason))
    } finally {
      setExportBusy(false)
    }
  }

  if (!user) return null
  if (loading) return <LoadingState label="Loading your insurance overview" />

  if (user.role === 'CUSTOMER') {
    const activePolicies = policies.filter(
      (policy) => policy.effective_status === 'ACTIVE',
    )
    const pendingPolicies = policies.filter(
      (policy) => policy.effective_status === 'PENDING_PAYMENT',
    )
    const openClaims = claims.filter(
      (claim) =>
        claim.review_status === 'SUBMITTED' ||
        claim.review_status === 'UNDER_REVIEW',
    )
    const coverage = activePolicies.reduce(
      (total, policy) => total + Number(policy.remaining_coverage),
      0,
    )
    return (
      <div className="space-y-7">
        {error && <ErrorBanner message={error} />}
        <section className="relative overflow-hidden rounded-3xl bg-gradient-to-br from-indigo-700 via-indigo-600 to-blue-500 p-6 text-white shadow-soft sm:p-9">
          <div className="absolute -right-10 -top-20 size-72 rounded-full border-[35px] border-white/[.07]" />
          <div className="absolute -bottom-28 right-48 size-64 rounded-full bg-cyan-300/10 blur-2xl" />
          <div className="relative max-w-2xl">
            <p className="text-xs font-semibold uppercase tracking-[.18em] text-indigo-100/80">Your cover, at a glance</p>
            <h2 className="mt-3 text-3xl font-semibold tracking-tight sm:text-4xl">Good to see you, {customer?.name.split(' ')[0] ?? user.name.split(' ')[0]}.</h2>
            <p className="mt-3 max-w-lg text-sm leading-6 text-indigo-100">
              Your insurance portfolio is ready when you are. Review your
              coverage, make a payment, or follow a claim.
            </p>
            <div className="mt-6 flex flex-wrap gap-3">
              <Link className="btn rounded-xl bg-white px-4 py-2.5 text-sm font-semibold text-indigo-700 hover:bg-indigo-50" to="/app/policies">
                View my policies <ArrowUpRight size={16} />
              </Link>
              <Link className="btn rounded-xl border border-white/25 bg-white/10 px-4 py-2.5 text-sm font-semibold text-white hover:bg-white/15" to="/app/claims">
                Track a claim
              </Link>
            </div>
          </div>
        </section>
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <MetricCard detail="Currently in force" icon={ShieldCheck} label="Active policies" tint="bg-emerald-50 text-emerald-700" value={String(activePolicies.length)} />
          <MetricCard detail="Ready for a mock payment" icon={IndianRupee} label="Awaiting payment" tint="bg-amber-50 text-amber-700" value={String(pendingPolicies.length)} />
          <MetricCard detail="Across active policies" icon={BriefcaseBusiness} label="Remaining cover" tint="bg-indigo-50 text-indigo-700" value={formatInr(coverage)} />
          <MetricCard detail="Submitted or under review" icon={Clock3} label="Open claims" tint="bg-blue-50 text-blue-700" value={String(openClaims.length)} />
        </div>
        <section className="panel overflow-hidden">
          <div className="flex items-center justify-between border-b border-slate-100 px-5 py-5 sm:px-6">
            <div>
              <h3 className="font-bold text-slate-900">Your latest policies</h3>
              <p className="mt-1 text-xs text-slate-500">A quick look at your coverage</p>
            </div>
            <Link className="text-sm font-semibold text-indigo-700" to="/app/policies">All policies <ArrowUpRight className="ml-1 inline" size={15} /></Link>
          </div>
          {policies.length ? (
            <div className="mobile-scroll">
              <table className="w-full min-w-[640px]">
                <thead><tr><th className="table-head px-5 py-3">Policy</th><th className="table-head px-5 py-3">Coverage</th><th className="table-head px-5 py-3">Renewal date</th><th className="table-head px-5 py-3">Status</th></tr></thead>
                <tbody>{policies.slice(0, 5).map((policy) => (
                  <tr key={policy.id}>
                    <td className="table-cell"><span className="font-semibold text-slate-800">{policy.policy_number}</span><span className="mt-1 block text-xs text-slate-400">{policy.policy_type} cover</span></td>
                    <td className="table-cell">{formatInr(policy.coverage_amount)}</td>
                    <td className="table-cell">{formatDate(policy.end_date)}</td>
                    <td className="table-cell"><StatusBadge value={policy.effective_status} /></td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
          ) : <EmptyState detail="Your policies will appear here after they are issued." title="No policies yet" />}
        </section>
        <section className="panel overflow-hidden">
          <div className="flex items-center justify-between border-b border-slate-100 px-5 py-5 sm:px-6">
            <div><h3 className="font-bold text-slate-900">Claims activity</h3><p className="mt-1 text-xs text-slate-500">Recent submissions and decisions</p></div>
            <Link className="text-sm font-semibold text-indigo-700" to="/app/claims">Open claims <ArrowUpRight className="ml-1 inline" size={15} /></Link>
          </div>
          {claims.length ? <div className="divide-y divide-slate-100">{claims.slice(0, 4).map((claim) => (
            <div className="flex items-center justify-between gap-4 px-5 py-4 sm:px-6" key={claim.id}>
              <div><p className="text-sm font-semibold text-slate-800">{claim.claim_number}</p><p className="mt-1 text-xs text-slate-500">{claim.policy.policy_number} · filed {formatDate(claim.created_at)}</p></div>
              <StatusBadge value={claim.review_status} />
            </div>
          ))}</div> : <EmptyState detail="Eligible incidents can be submitted from the claims workspace." title="No claims to show" />}
        </section>
      </div>
    )
  }

  if (!summary) {
    return <ErrorBanner message={error || 'Dashboard data is not available.'} />
  }

  const policyEntries = Object.entries(summary.policies_by_status)
  const policyTotal = Math.max(1, policyEntries.reduce((sum, [, count]) => sum + count, 0))
  return (
    <div className="space-y-7">
      {error && <ErrorBanner message={error} />}
      <section className="flex flex-col justify-between gap-5 sm:flex-row sm:items-end">
        <div>
          <p className="text-sm text-slate-500">Portfolio snapshot</p>
          <h2 className="mt-1 text-3xl font-bold tracking-tight text-slate-900">Good morning, {user.name.split(' ')[0]}.</h2>
          <p className="mt-2 text-sm text-slate-500">
            {user.role === 'ADMIN' ? 'Here is what is happening across your insurance portfolio.' : 'Here is the latest across your assigned customer portfolio.'}
          </p>
        </div>
        <div className="flex gap-2">
          <Link className="btn-secondary" to="/app/claims"><FileCheck2 size={16} /> Review claims</Link>
          {user.role === 'ADMIN' && <Link className="btn-primary" to="/app/customers"><Users size={16} /> Add customer</Link>}
        </div>
      </section>

      <section className="panel flex flex-col gap-4 p-5 sm:p-6">
        <div>
          <h3 className="font-bold text-slate-900">Financial and claims exports</h3>
          <p className="mt-1 text-xs text-slate-500">Choose a date range up to 366 days. Exports follow your {user.role === 'ADMIN' ? 'global' : 'assigned portfolio'} access.</p>
        </div>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <label className="block"><span className="field-label">From date</span><input className="field" max={exportDates.toDate} onChange={(event) => setExportDates((current) => ({ ...current, fromDate: event.target.value }))} type="date" value={exportDates.fromDate} /></label>
          <label className="block"><span className="field-label">To date</span><input className="field" min={exportDates.fromDate} onChange={(event) => setExportDates((current) => ({ ...current, toDate: event.target.value }))} type="date" value={exportDates.toDate} /></label>
          <label className="block"><span className="field-label">Payment status</span><select className="field" onChange={(event) => setPaymentStatus(event.target.value)} value={paymentStatus}><option value="">All statuses</option><option value="PAID">Paid</option><option value="FAILED">Failed</option></select></label>
          <div className="flex items-end gap-2">
            <button className="btn-secondary w-full" disabled={exportBusy} onClick={() => void exportReport('payments')} type="button"><FileDown size={15} /> Payments CSV</button>
            <button className="btn-primary w-full" disabled={exportBusy} onClick={() => void exportReport('claims')} type="button"><FileDown size={15} /> Claims CSV</button>
          </div>
        </div>
      </section>

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <MetricCard detail="Assigned customer profiles" icon={Users} label="Customers" tint="bg-indigo-50 text-indigo-700" value={summary.total_customers.toLocaleString('en-IN')} />
        <MetricCard detail="Successful payments only" icon={IndianRupee} label="Cash collected" tint="bg-emerald-50 text-emerald-700" value={formatInr(summary.total_cash_collected_inr)} />
        <MetricCard detail="Current portfolio" icon={BriefcaseBusiness} label="Open claims" tint="bg-amber-50 text-amber-700" value={summary.open_claims_count.toLocaleString('en-IN')} />
        <MetricCard detail={`Payout ratio ${summary.claim_payout_ratio_percent}%`} icon={ShieldCheck} label="Approved payouts" tint="bg-blue-50 text-blue-700" value={formatInr(summary.total_approved_payout_inr)} />
      </div>

      <div className="grid gap-5 xl:grid-cols-[minmax(0,1.65fr)_minmax(280px,.8fr)]">
        <section className="panel p-5 sm:p-6">
          <div className="mb-5 flex items-start justify-between gap-4">
            <div><h3 className="font-bold text-slate-900">Monthly cash collections</h3><p className="mt-1 text-xs text-slate-500">INR received from successful payments</p></div>
            <span className="rounded-lg bg-indigo-50 px-2.5 py-1 text-[11px] font-semibold text-indigo-700">Last 6 months</span>
          </div>
          <div className="chart-wrap">
            {monthlyChart && <Bar data={monthlyChart} options={{
              responsive: true,
              maintainAspectRatio: false,
              plugins: {
                legend: { display: false },
                tooltip: { callbacks: { label: (context) => ` ${formatInr(Number(context.raw))}` } },
              },
              scales: {
                x: { grid: { display: false }, border: { display: false }, ticks: { color: '#94a3b8', font: { size: 11 } } },
                y: { beginAtZero: true, border: { display: false, dash: [4, 5] }, grid: { color: '#f1f5f9' }, ticks: { color: '#94a3b8', font: { size: 10 }, callback: (value) => `₹${Number(value).toLocaleString('en-IN')}` } },
              },
            }} />}
          </div>
          <div className="mt-4 flex items-center justify-between border-t border-slate-100 pt-4 text-sm">
            <span className="text-slate-500">Total cash collected</span>
            <span className="font-bold text-slate-900">{formatInr(summary.total_cash_collected_inr)}</span>
          </div>
        </section>
        <section className="panel p-5 sm:p-6">
          <div className="mb-4"><h3 className="font-bold text-slate-900">Claim outcomes</h3><p className="mt-1 text-xs text-slate-500">Claims by current review decision</p></div>
          <div className="chart-wrap mx-auto max-w-[290px]">
            {claimsChart && <Doughnut data={claimsChart} options={{
              responsive: true,
              maintainAspectRatio: false,
              cutout: '70%',
              plugins: {
                legend: { display: false },
                tooltip: { callbacks: { label: (context) => ` ${context.label}: ${context.raw}` } },
              },
            }} />}
            <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
              <span className="text-3xl font-bold text-slate-900">{summary.claim_outcomes.reduce((total, outcome) => total + outcome.count, 0)}</span>
              <span className="mt-1 text-xs text-slate-400">total claims</span>
            </div>
          </div>
          <div className="mt-4 space-y-3">
            {summary.claim_outcomes.map((outcome) => (
              <div className="flex items-center justify-between gap-3 text-xs" key={outcome.status}>
                <span className="flex items-center gap-2 text-slate-500"><span className="size-2 rounded-full" style={{ backgroundColor: CLAIM_COLORS[outcome.status] }} />{outcome.status.replaceAll('_', ' ')}</span>
                <span className="font-semibold text-slate-800">{outcome.count} <span className="ml-1 font-normal text-slate-400">{formatInr(outcome.approved_amount)}</span></span>
              </div>
            ))}
          </div>
        </section>
      </div>

      <section className="panel p-5 sm:p-6">
        <div className="mb-5 flex items-center justify-between">
          <div><h3 className="font-bold text-slate-900">Policy portfolio</h3><p className="mt-1 text-xs text-slate-500">Policies grouped by effective status</p></div>
          <Link className="text-sm font-semibold text-indigo-700" to="/app/policies">View policies <ArrowUpRight className="ml-1 inline" size={14} /></Link>
        </div>
        <div className="grid gap-5 sm:grid-cols-2 xl:grid-cols-4">
          {policyEntries.map(([status, count]) => (
            <div key={status}>
              <div className="mb-2 flex items-center justify-between text-sm"><span className="text-slate-500">{status.replaceAll('_', ' ')}</span><span className="font-bold text-slate-800">{count}</span></div>
              <div className="h-2 overflow-hidden rounded-full bg-slate-100"><div className="h-full rounded-full" style={{ backgroundColor: POLICY_COLORS[status], width: `${(count / policyTotal) * 100}%` }} /></div>
            </div>
          ))}
        </div>
      </section>

      <div className="grid gap-5 xl:grid-cols-2">
        <section className="panel p-5 sm:p-6">
          <div className="flex items-center gap-3"><span className="grid size-10 place-items-center rounded-xl bg-emerald-50 text-emerald-700"><ShieldCheck size={18} /></span><div><h3 className="font-bold text-slate-900">Claim exposure</h3><p className="mt-1 text-xs text-slate-500">Amounts submitted versus approved</p></div></div>
          <div className="mt-5 grid grid-cols-2 gap-4">
            <div className="rounded-xl bg-slate-50 p-4"><p className="text-xs text-slate-500">Total claimed</p><p className="mt-2 text-lg font-bold text-slate-900">{formatInr(summary.total_claimed_inr)}</p></div>
            <div className="rounded-xl bg-emerald-50/70 p-4"><p className="text-xs text-emerald-700">Approved payout</p><p className="mt-2 text-lg font-bold text-emerald-800">{formatInr(summary.total_approved_payout_inr)}</p></div>
          </div>
        </section>
        <section className="flex items-center justify-between gap-5 rounded-2xl bg-[#101b34] p-5 text-white sm:p-6">
          <div><div className="flex items-center gap-2 text-indigo-200"><Clock3 size={16} /><span className="text-xs font-semibold uppercase tracking-wider">Stay on top</span></div><h3 className="mt-2 text-lg font-semibold">Keep the portfolio moving.</h3><p className="mt-1 text-sm text-slate-400">Review open claims and follow up on customer needs.</p></div>
          <Link aria-label="Open claims" className="grid size-11 shrink-0 place-items-center rounded-xl bg-white/10 hover:bg-white/20" to="/app/claims"><ArrowUpRight size={19} /></Link>
        </section>
      </div>
    </div>
  )
}
