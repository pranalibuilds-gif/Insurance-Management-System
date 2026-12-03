import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'
import { authApi } from '../api/endpoints'
import {
  clearTokens,
  getApiError,
  hasSession,
  storeTokens,
} from '../api/client'
import type { Session, User } from '../types/domain'
import { AuthContext } from './auth-context'

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [loading, setLoading] = useState(true)
  const [sessionNotice, setSessionNotice] = useState('')

  const acceptSession = useCallback((session: Session) => {
    storeTokens(session.access_token, session.refresh_token)
    setUser(session.user)
    setSessionNotice('')
  }, [])

  const logout = useCallback(() => {
    clearTokens()
    setUser(null)
    setSessionNotice('')
  }, [])

  useEffect(() => {
    let active = true
    const hydrate = async () => {
      try {
        if (!hasSession()) return
        const access = sessionStorage.getItem('coverly.access')
        const refresh = sessionStorage.getItem('coverly.refresh')
        if (!access && refresh) {
          storeTokens(await authApi.refresh(refresh))
        }
        const currentUser = await authApi.me()
        if (active) setUser(currentUser)
      } catch (reason) {
        clearTokens()
        if (active) {
          setUser(null)
          setSessionNotice(getApiError(reason))
        }
      } finally {
        if (active) setLoading(false)
      }
    }
    void hydrate()

    const onUnauthorized = () => {
      if (active) {
        setUser(null)
        setSessionNotice('Your session expired. Please sign in again.')
      }
    }
    window.addEventListener('coverly:unauthorized', onUnauthorized)
    return () => {
      active = false
      window.removeEventListener('coverly:unauthorized', onUnauthorized)
    }
  }, [])

  const login = useCallback(
    async (email: string, password: string) => {
      acceptSession(await authApi.login(email, password))
    },
    [acceptSession],
  )

  const register = useCallback(
    async (body: Parameters<typeof authApi.register>[0]) => {
      acceptSession(await authApi.register(body))
    },
    [acceptSession],
  )

  const activate = useCallback(
    async (body: Parameters<typeof authApi.activate>[0]) => {
      acceptSession(await authApi.activate(body))
    },
    [acceptSession],
  )

  const value = useMemo(
    () => ({ user, loading, sessionNotice, login, register, activate, logout }),
    [user, loading, sessionNotice, login, register, activate, logout],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
