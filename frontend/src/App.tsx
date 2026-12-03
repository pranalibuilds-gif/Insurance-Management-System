import { Suspense, lazy, useEffect, type ReactNode } from 'react'
import {
  BrowserRouter,
  Navigate,
  Outlet,
  Route,
  Routes,
  useLocation,
} from 'react-router-dom'
import { DashboardLayout } from './components/DashboardLayout'
import { LoadingState } from './components/ui'
import { AuthProvider } from './context/AuthContext'
import { useAuth } from './context/useAuth'
import { ActivatePage, LoginPage, RegisterPage } from './pages/AuthPages'
import type { UserRole } from './types/domain'

const DashboardPage = lazy(() =>
  import('./pages/DashboardPage').then((module) => ({
    default: module.DashboardPage,
  })),
)
const CustomersPage = lazy(() =>
  import('./pages/CustomersPage').then((module) => ({
    default: module.CustomersPage,
  })),
)
const ProductsPage = lazy(() =>
  import('./pages/ProductsPage').then((module) => ({
    default: module.ProductsPage,
  })),
)
const PoliciesPage = lazy(() =>
  import('./pages/PoliciesPage').then((module) => ({
    default: module.PoliciesPage,
  })),
)
const ClaimsPage = lazy(() =>
  import('./pages/ClaimsPage').then((module) => ({
    default: module.ClaimsPage,
  })),
)
const UsersPage = lazy(() =>
  import('./pages/AdminPages').then((module) => ({
    default: module.UsersPage,
  })),
)
const AuditPage = lazy(() =>
  import('./pages/AdminPages').then((module) => ({
    default: module.AuditPage,
  })),
)

function RequireUser() {
  const { user, loading } = useAuth()
  const location = useLocation()
  if (loading) {
    return (
      <div className="grid min-h-screen place-items-center bg-canvas">
        <LoadingState />
      </div>
    )
  }
  return user ? <Outlet /> : <Navigate replace to="/login" state={{ from: location }} />
}

function RequireRoles({
  roles,
  children,
}: {
  roles: UserRole[]
  children: ReactNode
}) {
  const { user } = useAuth()
  return user && roles.includes(user.role) ? (
    children
  ) : (
    <Navigate replace to="/app/dashboard" />
  )
}

function AuthRedirect({ children }: { children: ReactNode }) {
  const { user, loading } = useAuth()
  if (loading) return <LoadingState />
  return user ? <Navigate replace to="/app/dashboard" /> : children
}

function RouteTable() {
  useEffect(() => {
    document.documentElement.lang = 'en'
  }, [])
  return (
    <Suspense fallback={<div className="grid min-h-screen place-items-center bg-canvas"><LoadingState label="Opening workspace" /></div>}>
    <Routes>
      <Route
        element={
          <AuthRedirect>
            <LoginPage />
          </AuthRedirect>
        }
        path="/login"
      />
      <Route
        element={
          <AuthRedirect>
            <RegisterPage />
          </AuthRedirect>
        }
        path="/register"
      />
      <Route element={<ActivatePage />} path="/activate" />
      <Route element={<RequireUser />}>
        <Route element={<DashboardLayout />} path="/app">
          <Route element={<Navigate replace to="/app/dashboard" />} index />
          <Route element={<DashboardPage />} path="dashboard" />
          <Route
            element={
              <RequireRoles roles={['ADMIN', 'AGENT']}>
                <CustomersPage />
              </RequireRoles>
            }
            path="customers"
          />
          <Route element={<ProductsPage />} path="products" />
          <Route element={<PoliciesPage />} path="policies" />
          <Route element={<ClaimsPage />} path="claims" />
          <Route
            element={
              <RequireRoles roles={['ADMIN']}>
                <UsersPage />
              </RequireRoles>
            }
            path="users"
          />
          <Route
            element={
              <RequireRoles roles={['ADMIN']}>
                <AuditPage />
              </RequireRoles>
            }
            path="audit"
          />
          <Route element={<Navigate replace to="/app/dashboard" />} path="*" />
        </Route>
      </Route>
      <Route element={<Navigate replace to="/app/dashboard" />} path="*" />
    </Routes>
    </Suspense>
  )
}

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <RouteTable />
      </AuthProvider>
    </BrowserRouter>
  )
}
