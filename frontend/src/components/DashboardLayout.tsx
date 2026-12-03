import { useState } from 'react'
import {
  Activity,
  BadgeCheck,
  Bell,
  BriefcaseBusiness,
  ChevronDown,
  ClipboardList,
  FileClock,
  LayoutDashboard,
  LogOut,
  Menu,
  PackageOpen,
  Shield,
  Users,
  X,
} from 'lucide-react'
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom'
import { useAuth } from '../context/useAuth'
import type { UserRole } from '../types/domain'

const NAV_ITEMS: Array<{
  label: string
  path: string
  icon: typeof LayoutDashboard
  roles: UserRole[]
}> = [
  { label: 'Overview', path: '/app/dashboard', icon: LayoutDashboard, roles: ['ADMIN', 'AGENT', 'CUSTOMER'] },
  { label: 'Customers', path: '/app/customers', icon: Users, roles: ['ADMIN', 'AGENT'] },
  { label: 'Products', path: '/app/products', icon: PackageOpen, roles: ['ADMIN', 'AGENT', 'CUSTOMER'] },
  { label: 'Policies', path: '/app/policies', icon: BriefcaseBusiness, roles: ['ADMIN', 'AGENT', 'CUSTOMER'] },
  { label: 'Claims', path: '/app/claims', icon: ClipboardList, roles: ['ADMIN', 'AGENT', 'CUSTOMER'] },
  { label: 'Team access', path: '/app/users', icon: Shield, roles: ['ADMIN'] },
  { label: 'Audit trail', path: '/app/audit', icon: FileClock, roles: ['ADMIN'] },
]

const TITLE_MAP: Record<string, string> = {
  '/app/dashboard': 'Overview',
  '/app/customers': 'Customer portfolio',
  '/app/products': 'Product catalog',
  '/app/policies': 'Policy center',
  '/app/claims': 'Claims workspace',
  '/app/users': 'Team access',
  '/app/audit': 'Audit trail',
}

export function DashboardLayout() {
  const { user, logout } = useAuth()
  const { pathname } = useLocation()
  const [mobileOpen, setMobileOpen] = useState(false)
  if (!user) return null

  const navigation = NAV_ITEMS.filter((item) => item.roles.includes(user.role))
  const title = TITLE_MAP[pathname] ?? 'Insurance workspace'
  const initials = user.name
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0])
    .join('')
    .toUpperCase()

  return (
    <div className="min-h-screen bg-canvas text-ink">
      {mobileOpen && (
        <button
          aria-label="Close navigation"
          className="fixed inset-0 z-30 bg-slate-950/40 md:hidden"
          onClick={() => setMobileOpen(false)}
          type="button"
        />
      )}
      <aside
        className={`fixed inset-y-0 left-0 z-40 flex w-[260px] flex-col bg-[#101b34] text-white transition-transform md:translate-x-0 ${mobileOpen ? 'translate-x-0' : '-translate-x-full'}`}
      >
        <div className="flex h-[76px] items-center justify-between border-b border-white/10 px-6">
          <Link className="flex items-center gap-3" to="/app/dashboard">
            <span className="grid size-10 place-items-center rounded-xl bg-indigo-500 text-white shadow-lg shadow-indigo-950/30">
              <BadgeCheck size={23} strokeWidth={2.2} />
            </span>
            <span>
              <span className="block text-base font-bold tracking-tight">Coverly</span>
              <span className="block text-[10px] font-medium uppercase tracking-[.2em] text-slate-400">Insurance desk</span>
            </span>
          </Link>
          <button
            aria-label="Close navigation"
            className="rounded-lg p-2 text-slate-400 md:hidden"
            onClick={() => setMobileOpen(false)}
            type="button"
          >
            <X size={18} />
          </button>
        </div>

        <div className="mx-4 mt-6 rounded-2xl border border-white/10 bg-white/[.04] p-4">
          <div className="flex items-center gap-3">
            <span className="grid size-10 place-items-center rounded-full bg-indigo-400/20 text-sm font-bold text-indigo-200">
              {initials}
            </span>
            <div className="min-w-0">
              <p className="truncate text-sm font-semibold">{user.name}</p>
              <p className="mt-0.5 truncate text-xs text-slate-400">{user.role.toLowerCase()}</p>
            </div>
            <ChevronDown className="ml-auto text-slate-500" size={16} />
          </div>
        </div>

        <nav aria-label="Main navigation" className="scrollbar-thin mt-7 flex-1 overflow-y-auto px-3">
          <p className="px-3 pb-3 text-[10px] font-semibold uppercase tracking-[.18em] text-slate-500">Workspace</p>
          <div className="space-y-1">
            {navigation.map(({ label, path, icon: Icon }) => (
              <NavLink
                className={({ isActive }) =>
                  `group flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition ${isActive ? 'bg-indigo-500 text-white shadow-md shadow-indigo-950/25' : 'text-slate-300 hover:bg-white/[.07] hover:text-white'}`
                }
                key={path}
                onClick={() => setMobileOpen(false)}
                to={path}
              >
                <Icon size={18} strokeWidth={1.8} />
                {label}
              </NavLink>
            ))}
          </div>
          <div className="mx-3 my-6 border-t border-white/10" />
          <div className="rounded-xl bg-gradient-to-br from-indigo-500/15 to-cyan-400/10 p-4">
            <div className="mb-2 flex items-center gap-2 text-indigo-200">
              <Activity size={16} />
              <span className="text-xs font-semibold">Coverage, made clear</span>
            </div>
            <p className="text-xs leading-5 text-slate-400">One place to manage people, protection, and claims.</p>
          </div>
        </nav>

        <div className="border-t border-white/10 p-4">
          <button
            className="flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-sm text-slate-300 transition hover:bg-white/[.07] hover:text-white"
            onClick={logout}
            type="button"
          >
            <LogOut size={18} />
            Sign out
          </button>
          <p className="px-3 pt-3 text-[10px] text-slate-600">COVERLY · DEMO WORKSPACE</p>
        </div>
      </aside>

      <div className="flex min-h-screen flex-col md:pl-[260px]">
        <header className="sticky top-0 z-20 flex h-[76px] items-center justify-between border-b border-slate-200/80 bg-white/90 px-4 backdrop-blur-xl sm:px-7 lg:px-10">
          <div className="flex items-center gap-3">
            <button
              aria-label="Open navigation"
              className="rounded-xl border border-slate-200 p-2 text-slate-600 md:hidden"
              onClick={() => setMobileOpen(true)}
              type="button"
            >
              <Menu size={19} />
            </button>
            <div>
              <p className="text-[11px] font-medium uppercase tracking-[.16em] text-slate-400">Insurance management</p>
              <h1 className="mt-0.5 text-lg font-bold tracking-tight text-slate-900">{title}</h1>
            </div>
          </div>
          <div className="flex items-center gap-3">
            <span className="hidden items-center gap-2 rounded-full bg-emerald-50 px-3 py-1.5 text-xs font-medium text-emerald-700 sm:inline-flex">
              <span className="size-1.5 rounded-full bg-emerald-500" /> Secure session
            </span>
            <button aria-label="Notifications" className="relative rounded-xl border border-slate-200 p-2.5 text-slate-500 hover:bg-slate-50" type="button">
              <Bell size={17} />
              <span className="absolute right-2 top-2 size-1.5 rounded-full bg-indigo-500" />
            </button>
            <span className="hidden size-9 place-items-center rounded-full bg-indigo-100 text-xs font-bold text-indigo-700 sm:grid">{initials}</span>
          </div>
        </header>

        <main className="app-scroll flex-1 px-4 py-6 sm:px-7 lg:px-10 lg:py-8">
          <div className="mx-auto w-full max-w-[1440px]">
            <Outlet />
          </div>
        </main>
        <footer className="border-t border-slate-200/70 px-7 py-4 text-center text-[11px] text-slate-400">
          Coverly workspace · Mock payment outcomes are simulation-only
        </footer>
      </div>
    </div>
  )
}
