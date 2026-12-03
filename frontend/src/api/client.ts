import axios, {
  type AxiosError,
  type InternalAxiosRequestConfig,
} from 'axios'
import type { ApiEnvelope } from '../types/domain'

const ACCESS_TOKEN_KEY = 'coverly.access'
const REFRESH_TOKEN_KEY = 'coverly.refresh'
const baseURL = import.meta.env.VITE_API_BASE_URL ?? ''

export const http = axios.create({
  baseURL,
  headers: { Accept: 'application/json' },
  timeout: 20_000,
})

export function storeTokens(accessToken: string, refreshToken?: string): void {
  sessionStorage.setItem(ACCESS_TOKEN_KEY, accessToken)
  if (refreshToken) sessionStorage.setItem(REFRESH_TOKEN_KEY, refreshToken)
}

export function clearTokens(): void {
  sessionStorage.removeItem(ACCESS_TOKEN_KEY)
  sessionStorage.removeItem(REFRESH_TOKEN_KEY)
}

export function hasSession(): boolean {
  return Boolean(
    sessionStorage.getItem(ACCESS_TOKEN_KEY) ||
      sessionStorage.getItem(REFRESH_TOKEN_KEY),
  )
}

function isAuthEndpoint(url = ''): boolean {
  return [
    '/auth/login',
    '/auth/register',
    '/auth/activate',
    '/auth/refresh',
  ].some((path) => url.includes(path))
}

let refreshInFlight: Promise<string> | null = null

async function refreshAccessToken(): Promise<string> {
  if (!refreshInFlight) {
    const refreshToken = sessionStorage.getItem(REFRESH_TOKEN_KEY)
    if (!refreshToken) throw new Error('No refresh token is available.')
    refreshInFlight = axios
      .post<ApiEnvelope<{ access_token: string }>>(
        `${baseURL}/api/v1/auth/refresh`,
        null,
        {
          headers: { Authorization: `Bearer ${refreshToken}` },
          timeout: 20_000,
        },
      )
      .then(({ data }) => {
        storeTokens(data.data.access_token)
        return data.data.access_token
      })
      .finally(() => {
        refreshInFlight = null
      })
  }
  return refreshInFlight
}

http.interceptors.request.use((config: InternalAxiosRequestConfig) => {
  const accessToken = sessionStorage.getItem(ACCESS_TOKEN_KEY)
  if (accessToken && !config.headers.Authorization) {
    config.headers.Authorization = `Bearer ${accessToken}`
  }
  return config
})

http.interceptors.response.use(
  (response) => response,
  async (error: AxiosError) => {
    const request = error.config as
      | (InternalAxiosRequestConfig & { _retry?: boolean })
      | undefined
    if (
      error.response?.status !== 401 ||
      !request ||
      request._retry ||
      isAuthEndpoint(request.url)
    ) {
      return Promise.reject(error)
    }

    request._retry = true
    try {
      const accessToken = await refreshAccessToken()
      request.headers.Authorization = `Bearer ${accessToken}`
      return http.request(request)
    } catch (refreshError) {
      clearTokens()
      window.dispatchEvent(new Event('coverly:unauthorized'))
      return Promise.reject(refreshError)
    }
  },
)

export function getApiError(error: unknown): string {
  if (axios.isAxiosError(error)) {
    const apiMessage = error.response?.data?.error?.message
    if (typeof apiMessage === 'string') return apiMessage
    if (error.code === 'ECONNABORTED') {
      return 'The request timed out. Please try again.'
    }
    if (!error.response) {
      return 'Unable to reach the insurance service. Check your connection and try again.'
    }
    return `The request failed (${error.response.status}). Please try again.`
  }
  return error instanceof Error ? error.message : 'Something went wrong.'
}
