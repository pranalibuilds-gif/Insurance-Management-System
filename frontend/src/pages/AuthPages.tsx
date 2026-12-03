import { useState, type FormEvent, type ReactNode } from 'react'
import { ArrowLeft, ArrowRight, BadgeCheck, ShieldCheck } from 'lucide-react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { getApiError } from '../api/client'
import { useAuth } from '../context/useAuth'
import { ErrorBanner, Field } from '../components/ui'

function AuthFrame({
  eyebrow,
  title,
  detail,
  children,
}: {
  eyebrow: string
  title: string
  detail: string
  children: ReactNode
}) {
  return (
    <main className="grid min-h-screen bg-white lg:grid-cols-[minmax(380px,1fr)_minmax(480px,1.1fr)]">
      <section className="relative hidden overflow-hidden bg-[#101b34] p-12 text-white lg:flex lg:flex-col lg:justify-between xl:p-16">
        <div className="absolute -left-24 top-40 size-80 rounded-full bg-indigo-500/15 blur-3xl" />
        <div className="absolute -bottom-16 right-0 size-96 rounded-full bg-cyan-400/10 blur-3xl" />
        <div className="relative">
          <Link className="inline-flex items-center gap-3" to="/login">
            <span className="grid size-11 place-items-center rounded-2xl bg-indigo-500">
              <BadgeCheck size={24} />
            </span>
            <span className="text-xl font-bold tracking-tight">Coverly</span>
          </Link>
        </div>
        <div className="relative max-w-xl">
          <span className="inline-flex items-center gap-2 rounded-full border border-white/10 bg-white/[.06] px-3 py-1.5 text-xs font-medium text-indigo-100">
            <ShieldCheck size={14} /> A clearer way to feel covered
          </span>
          <h1 className="mt-7 text-5xl font-semibold leading-[1.08] tracking-tight xl:text-6xl">
            Protection that moves with you.
          </h1>
          <p className="mt-6 max-w-lg text-base leading-7 text-slate-300">
            One calm place to understand your cover, keep documents close, and
            follow every claim with confidence.
          </p>
        </div>
        <div className="relative flex items-center justify-between text-xs text-slate-500">
          <span>Coverly insurance workspace</span>
          <span>Secure by design</span>
        </div>
      </section>

      <section className="flex items-center justify-center px-5 py-10 sm:px-10">
        <div className="w-full max-w-[430px]">
          <div className="mb-9 lg:hidden">
            <Link className="inline-flex items-center gap-2 font-bold text-slate-900" to="/login">
              <span className="grid size-9 place-items-center rounded-xl bg-indigo-600 text-white">
                <BadgeCheck size={20} />
              </span>
              Coverly
            </Link>
          </div>
          <p className="text-xs font-semibold uppercase tracking-[.18em] text-indigo-600">{eyebrow}</p>
          <h2 className="mt-3 text-3xl font-bold tracking-tight text-slate-900">{title}</h2>
          <p className="mt-2 text-sm leading-6 text-slate-500">{detail}</p>
          <div className="mt-8">{children}</div>
        </div>
      </section>
    </main>
  )
}

export function LoginPage() {
  const { login, sessionNotice } = useAuth()
  const navigate = useNavigate()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setError('')
    const form = new FormData(event.currentTarget)
    try {
      await login(String(form.get('email')), String(form.get('password')))
      navigate('/app/dashboard', { replace: true })
    } catch (reason) {
      setError(getApiError(reason))
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthFrame
      detail="Sign in to your account to manage policies, documents, and claims."
      eyebrow="Welcome back"
      title="Sign in to Coverly"
    >
      <form className="space-y-5" onSubmit={submit}>
        {(error || sessionNotice) && <ErrorBanner message={error || sessionNotice} />}
        <Field label="Email address">
          <input autoComplete="email" className="field" name="email" required type="email" />
        </Field>
        <Field label="Password">
          <input autoComplete="current-password" className="field" minLength={8} name="password" required type="password" />
        </Field>
        <button className="btn-primary w-full !py-3" disabled={busy} type="submit">
          {busy ? 'Signing in…' : 'Sign in'}
          {!busy && <ArrowRight size={17} />}
        </button>
      </form>
      <div className="mt-7 space-y-3 text-center text-sm text-slate-500">
        <p>
          New to Coverly?{' '}
          <Link className="font-semibold text-indigo-700 hover:text-indigo-800" to="/register">
            Create an account
          </Link>
        </p>
        <p>
          Have an activation code?{' '}
          <Link className="font-semibold text-indigo-700 hover:text-indigo-800" to="/activate">
            Activate account
          </Link>
        </p>
      </div>
    </AuthFrame>
  )
}

export function RegisterPage() {
  const { register } = useAuth()
  const navigate = useNavigate()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [collision, setCollision] = useState(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setError('')
    setCollision(false)
    const form = new FormData(event.currentTarget)
    const value = (key: string) => String(form.get(key) ?? '').trim()
    try {
      await register({
        name: value('name'),
        email: value('email'),
        password: value('password'),
        ...(value('dob') && { dob: value('dob') }),
        ...(value('phone') && { phone: value('phone') }),
        ...(value('address') && { address: value('address') }),
      })
      navigate('/app/dashboard', { replace: true })
    } catch (reason) {
      const message = getApiError(reason)
      setError(message)
      setCollision(/already|exists|activation/i.test(message))
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthFrame
      detail="Create your customer account to see your policies and keep your insurance documents in one place."
      eyebrow="Get started"
      title="Create your account"
    >
      <form className="space-y-4" onSubmit={submit}>
        {error && <ErrorBanner message={error} />}
        {collision && (
          <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
            If your profile was created by an Agent, activate it with the one-time code instead.{' '}
            <Link className="font-semibold underline" to="/activate">Go to activation</Link>
          </div>
        )}
        <Field label="Full name">
          <input autoComplete="name" className="field" maxLength={120} name="name" required />
        </Field>
        <Field label="Email address">
          <input autoComplete="email" className="field" name="email" required type="email" />
        </Field>
        <Field label="Password" hint="Use at least 8 characters.">
          <input autoComplete="new-password" className="field" minLength={8} name="password" required type="password" />
        </Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Date of birth">
            <input className="field" name="dob" type="date" />
          </Field>
          <Field label="Phone">
            <input autoComplete="tel" className="field" maxLength={32} name="phone" />
          </Field>
        </div>
        <Field label="Address">
          <textarea className="field min-h-20 resize-y" name="address" rows={2} />
        </Field>
        <button className="btn-primary w-full !py-3" disabled={busy} type="submit">
          {busy ? 'Creating account…' : 'Create account'}
          {!busy && <ArrowRight size={17} />}
        </button>
      </form>
      <p className="mt-6 text-center text-sm text-slate-500">
        Already have an account?{' '}
        <Link className="font-semibold text-indigo-700" to="/login">Sign in</Link>
      </p>
    </AuthFrame>
  )
}

export function ActivatePage() {
  const { activate } = useAuth()
  const navigate = useNavigate()
  const [search] = useSearchParams()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setError('')
    const form = new FormData(event.currentTarget)
    try {
      await activate({
        email: String(form.get('email')).trim(),
        activation_code: String(form.get('activation_code')).trim(),
        password: String(form.get('password')),
      })
      navigate('/app/dashboard', { replace: true })
    } catch (reason) {
      setError(getApiError(reason))
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthFrame
      detail="Use the one-time code shared by your Agent or Administrator to activate your customer profile."
      eyebrow="Customer activation"
      title="Finish setting up"
    >
      <form className="space-y-5" onSubmit={submit}>
        {error && <ErrorBanner message={error} />}
        <Field label="Email address">
          <input autoComplete="email" className="field" defaultValue={search.get('email') ?? ''} name="email" required type="email" />
        </Field>
        <Field label="One-time activation code">
          <input autoComplete="one-time-code" className="field font-mono" defaultValue={search.get('activation_code') ?? ''} name="activation_code" required />
        </Field>
        <Field label="Create password" hint="Use at least 8 characters.">
          <input autoComplete="new-password" className="field" minLength={8} name="password" required type="password" />
        </Field>
        <button className="btn-primary w-full !py-3" disabled={busy} type="submit">
          {busy ? 'Activating…' : 'Activate account'}
          {!busy && <ArrowRight size={17} />}
        </button>
      </form>
      <p className="mt-6 text-center text-sm text-slate-500">
        <Link className="inline-flex items-center gap-1 font-semibold text-indigo-700" to="/login">
          <ArrowLeft size={14} /> Back to sign in
        </Link>
      </p>
    </AuthFrame>
  )
}
