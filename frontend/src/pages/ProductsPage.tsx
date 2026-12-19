import { useCallback, useEffect, useState, type FormEvent } from 'react'
import {
  Check,
  Edit3,
  History,
  PackageOpen,
  Plus,
  Search,
  ShieldCheck,
} from 'lucide-react'
import { productsApi } from '../api/endpoints'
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
  type PaginationMeta,
  type PolicyProduct,
  type PolicyProductVersion,
} from '../types/domain'

const EMPTY_META: PaginationMeta = { total: 0, page: 1, per_page: 20, pages: 0 }

const TYPE_ACCENTS: Record<string, string> = {
  HEALTH: 'from-emerald-500 to-teal-500',
  AUTO: 'from-blue-500 to-cyan-500',
  LIFE: 'from-violet-500 to-indigo-500',
  PROPERTY: 'from-amber-500 to-orange-500',
}

export function ProductsPage() {
  const { user } = useAuth()
  const [products, setProducts] = useState<PolicyProduct[]>([])
  const [meta, setMeta] = useState(EMPTY_META)
  const [page, setPage] = useState(1)
  const [type, setType] = useState('')
  const [search, setSearch] = useState('')
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [editor, setEditor] = useState<PolicyProduct | 'new' | null>(null)
  const [historyProduct, setHistoryProduct] = useState<PolicyProduct | null>(null)
  const [versions, setVersions] = useState<PolicyProductVersion[]>([])
  const [historyLoading, setHistoryLoading] = useState(false)
  const [historyError, setHistoryError] = useState('')

  const load = useCallback(async () => {
    try {
      const result = await productsApi.list({
        page,
        per_page: 100,
        policy_type: type || undefined,
      })
      setProducts(result.items)
      setMeta(result.meta)
      setError('')
    } catch (reason) {
      setError(getApiError(reason))
    } finally {
      setLoading(false)
    }
  }, [page, type])

  useEffect(() => { void Promise.resolve().then(load) }, [load])

  const filtered = products.filter((product) =>
    `${product.code} ${product.name} ${product.policy_type}`
      .toLowerCase()
      .includes(search.toLowerCase()),
  )

  async function saveProduct(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!editor) return
    setBusy(true)
    setError('')
    const form = new FormData(event.currentTarget)
    const value = (key: string) => String(form.get(key) ?? '').trim()
    const body = {
      code: value('code').toUpperCase(),
      name: value('name'),
      policy_type: value('policy_type') as PolicyProduct['policy_type'],
      description: value('description') || null,
      coverage_amount: value('coverage_amount'),
      base_premium: value('base_premium'),
      duration_days: Number(value('duration_days')),
      is_active: form.get('is_active') === 'on',
    }
    try {
      if (editor === 'new') {
        await productsApi.create(body)
      } else {
        await productsApi.update(editor.id, body)
      }
      setEditor(null)
      await load()
    } catch (reason) {
      setError(getApiError(reason))
    } finally {
      setBusy(false)
    }
  }

  async function toggleActive(product: PolicyProduct) {
    setBusy(true)
    setError('')
    try {
      await productsApi.update(product.id, { is_active: !product.is_active })
      await load()
    } catch (reason) {
      setError(getApiError(reason))
    } finally {
      setBusy(false)
    }
  }

  async function showVersions(product: PolicyProduct) {
    setHistoryProduct(product)
    setVersions([])
    setHistoryError('')
    setHistoryLoading(true)
    try {
      setVersions(await productsApi.listVersions(product.id))
    } catch (reason) {
      setHistoryError(getApiError(reason))
    } finally {
      setHistoryLoading(false)
    }
  }

  return (
    <div className="space-y-6">
      {error && <ErrorBanner message={error} onDismiss={() => setError('')} />}
      <section className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
        <div>
          <p className="text-sm text-slate-500">Explore configured insurance products and their coverage terms.</p>
          <h2 className="mt-1 text-2xl font-bold text-slate-900">Product catalog</h2>
        </div>
        {user?.role === 'ADMIN' && <button className="btn-primary" onClick={() => setEditor('new')} type="button"><Plus size={17} /> Create product</button>}
      </section>

      <section className="panel flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="relative w-full sm:max-w-sm">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" size={16} />
          <input className="field pl-9" onChange={(event) => setSearch(event.target.value)} placeholder="Search products" value={search} />
        </div>
        <select aria-label="Filter product type" className="field sm:w-48" onChange={(event) => { setLoading(true); setType(event.target.value); setPage(1) }} value={type}>
          <option value="">All product types</option>
          <option value="HEALTH">Health</option>
          <option value="AUTO">Auto</option>
          <option value="LIFE">Life</option>
          <option value="PROPERTY">Property</option>
        </select>
      </section>

      {loading ? <LoadingState label="Loading product catalog" /> : filtered.length ? (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {filtered.map((product) => (
            <article className={`panel overflow-hidden transition hover:-translate-y-0.5 hover:shadow-soft ${!product.is_active ? 'opacity-75' : ''}`} key={product.id}>
              <div className={`h-1.5 bg-gradient-to-r ${TYPE_ACCENTS[product.policy_type]}`} />
              <div className="p-5 sm:p-6">
                <div className="flex items-start justify-between gap-3">
                  <span className="grid size-11 place-items-center rounded-2xl bg-slate-100 text-slate-600"><PackageOpen size={19} /></span>
                  <StatusBadge value={product.is_active ? 'ACTIVE' : 'INACTIVE'} />
                </div>
                <p className="mt-5 text-[11px] font-semibold uppercase tracking-[.15em] text-indigo-600">{product.policy_type} · {product.code}</p>
                <h3 className="mt-1 text-lg font-bold text-slate-900">{product.name}</h3>
                <p className="mt-2 min-h-10 text-sm leading-5 text-slate-500">{product.description || 'A flexible product designed to help protect what matters.'}</p>
                <div className="mt-5 grid grid-cols-2 gap-3">
                  <div className="rounded-xl bg-slate-50 p-3"><p className="text-[11px] text-slate-400">Coverage</p><p className="mt-1 font-bold text-slate-800">{formatInr(product.coverage_amount)}</p></div>
                  <div className="rounded-xl bg-indigo-50/70 p-3"><p className="text-[11px] text-indigo-500">Base premium</p><p className="mt-1 font-bold text-indigo-800">{formatInr(product.base_premium)}</p></div>
                </div>
                <div className="mt-4 flex items-center justify-between border-t border-slate-100 pt-4 text-xs text-slate-500">
                  <span className="inline-flex items-center gap-1.5"><ShieldCheck size={14} /> {product.duration_days} days cover</span>
                  <div className="flex items-center gap-1">
                    <button className="btn-secondary !px-2.5 !py-1.5 text-xs" onClick={() => void showVersions(product)} type="button"><History size={14} /> Versions</button>
                    {user?.role === 'ADMIN' && <><button aria-label={`Edit ${product.name}`} className="rounded-lg p-2 text-slate-500 hover:bg-slate-100" onClick={() => setEditor(product)} title="Edit product" type="button"><Edit3 size={15} /></button><button aria-label={`${product.is_active ? 'Deactivate' : 'Activate'} ${product.name}`} className="rounded-lg p-2 text-indigo-700 hover:bg-indigo-50" disabled={busy} onClick={() => void toggleActive(product)} title={product.is_active ? 'Deactivate product' : 'Activate product'} type="button">{product.is_active ? <span className="text-xs font-semibold">Pause</span> : <Check size={15} />}</button></>}
                  </div>
                </div>
              </div>
            </article>
          ))}
        </div>
      ) : <section className="panel"><EmptyState detail="Try a different product name or type." title="No products found" /></section>}

      {!loading && !search && <PaginationControls meta={meta} onChange={(nextPage) => { setLoading(true); setPage(nextPage) }} />}

      {editor && (
        <Modal description={editor === 'new' ? 'Add a configured product to the issuance catalog.' : 'Update terms for future policy issuance.'} onClose={() => setEditor(null)} title={editor === 'new' ? 'Create policy product' : 'Edit product'}>
          <form className="space-y-4" onSubmit={(event) => void saveProduct(event)}>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Product code"><input className="field uppercase" defaultValue={editor === 'new' ? '' : editor.code} maxLength={32} name="code" required /></Field>
              <Field label="Policy type"><select className="field" defaultValue={editor === 'new' ? 'HEALTH' : editor.policy_type} name="policy_type"><option value="HEALTH">Health</option><option value="AUTO">Auto</option><option value="LIFE">Life</option><option value="PROPERTY">Property</option></select></Field>
            </div>
            <Field label="Product name"><input className="field" defaultValue={editor === 'new' ? '' : editor.name} maxLength={160} name="name" required /></Field>
            <Field label="Description"><textarea className="field min-h-20" defaultValue={editor === 'new' ? '' : editor.description ?? ''} name="description" rows={2} /></Field>
            <div className="grid gap-4 sm:grid-cols-3">
              <Field label="Coverage (INR)"><input className="field" defaultValue={editor === 'new' ? '' : editor.coverage_amount} min="0.01" name="coverage_amount" required step="0.01" type="number" /></Field>
              <Field label="Base premium (INR)"><input className="field" defaultValue={editor === 'new' ? '' : editor.base_premium} min="0.01" name="base_premium" required step="0.01" type="number" /></Field>
              <Field label="Duration (days)"><input className="field" defaultValue={editor === 'new' ? 365 : editor.duration_days} min="1" name="duration_days" required type="number" /></Field>
            </div>
            <label className="flex items-center gap-2 text-sm text-slate-600"><input defaultChecked={editor === 'new' || editor.is_active} name="is_active" type="checkbox" /> Active and available for new policies</label>
            <FormActions busy={busy} onCancel={() => setEditor(null)} submitLabel={editor === 'new' ? 'Create product' : 'Save changes'} />
          </form>
        </Modal>
      )}
      {historyProduct && (
        <Modal
          description={`${historyProduct.name} · immutable commercial revisions`}
          onClose={() => setHistoryProduct(null)}
          title="Product version history"
          wide
        >
          {historyError && <ErrorBanner message={historyError} />}
          {historyLoading ? (
            <LoadingState label="Loading product versions" />
          ) : versions.length ? (
            <div className="space-y-3">
              {versions.map((version) => (
                <article className="rounded-xl border border-slate-200 p-4" key={version.id}>
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <h3 className="font-semibold text-slate-900">Version {version.version_number}</h3>
                    <div className="flex items-center gap-2">
                      {version.is_current && <StatusBadge value="ACTIVE" />}
                      <span className="text-xs text-slate-500">{formatDate(version.created_at)}</span>
                    </div>
                  </div>
                  <div className="mt-3 grid gap-3 text-sm sm:grid-cols-3">
                    <p><span className="text-slate-500">Coverage</span><strong className="ml-2">{formatInr(version.coverage_amount)}</strong></p>
                    <p><span className="text-slate-500">Base premium</span><strong className="ml-2">{formatInr(version.base_premium)}</strong></p>
                    <p><span className="text-slate-500">Duration</span><strong className="ml-2">{version.duration_days} days</strong></p>
                  </div>
                </article>
              ))}
            </div>
          ) : (
            <EmptyState detail="No product revisions are available." title="No versions found" />
          )}
        </Modal>
      )}
    </div>
  )
}
