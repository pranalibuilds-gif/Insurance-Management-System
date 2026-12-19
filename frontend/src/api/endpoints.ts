import { http } from './client'
import type {
  ApiEnvelope,
  AuditLog,
  Claim,
  ClaimApiDTO,
  Customer,
  DashboardSummary,
  DocumentRecord,
  NotificationItem,
  NotificationMeta,
  NotificationPage,
  Page,
  PaginatedEnvelope,
  PaymentReceipt,
  Policy,
  PolicyEndorsement,
  PolicyProduct,
  PolicyProductVersion,
  PremiumPayment,
  Query,
  Session,
  User,
} from '../types/domain'
import { normalizeClaim } from '../types/domain'
import { downloadBlob } from './download'

async function getData<T>(
  request: Promise<{ data: ApiEnvelope<T> }>,
): Promise<T> {
  return (await request).data.data
}

async function getPage<T>(
  request: Promise<{ data: PaginatedEnvelope<T> }>,
): Promise<Page<T>> {
  const response = (await request).data
  return { items: response.data, meta: response.meta }
}

export const authApi = {
  login: (email: string, password: string) =>
    getData(
      http.post<ApiEnvelope<Session>>('/api/v1/auth/login', {
        email,
        password,
      }),
    ),
  register: (body: {
    name: string
    email: string
    password: string
    dob?: string
    phone?: string
    address?: string
  }) =>
    getData(http.post<ApiEnvelope<Session>>('/api/v1/auth/register', body)),
  activate: (body: {
    email: string
    activation_code: string
    password: string
  }) =>
    getData(http.post<ApiEnvelope<Session>>('/api/v1/auth/activate', body)),
  me: () => getData(http.get<ApiEnvelope<User>>('/api/v1/auth/me')),
  refresh: async (refreshToken: string) => {
    const response = await http.post<ApiEnvelope<{ access_token: string }>>(
      '/api/v1/auth/refresh',
      null,
      { headers: { Authorization: `Bearer ${refreshToken}` } },
    )
    return response.data.data.access_token
  },
}

export const usersApi = {
  list: (params: Query = {}) =>
    getPage<User>(http.get<PaginatedEnvelope<User>>('/api/v1/users', { params })),
  create: (body: {
    name: string
    email: string
    password: string
    role: 'ADMIN' | 'AGENT'
  }) =>
    getData(http.post<ApiEnvelope<User>>('/api/v1/users', body)),
  setActive: (id: string, is_active: boolean) =>
    getData(
      http.patch<ApiEnvelope<User>>(`/api/v1/users/${id}/status`, {
        is_active,
      }),
    ),
}

export const customersApi = {
  list: (params: Query = {}) =>
    getPage<Customer>(
      http.get<PaginatedEnvelope<Customer>>('/api/v1/customers', { params }),
    ),
  me: () => getData(http.get<ApiEnvelope<Customer>>('/api/v1/customers/me')),
  get: (id: string) =>
    getData(http.get<ApiEnvelope<Customer>>(`/api/v1/customers/${id}`)),
  create: (body: {
    name: string
    email: string
    dob?: string
    phone?: string
    address?: string
    assigned_agent_id?: string
  }) =>
    getData(
      http.post<
        ApiEnvelope<{ customer: Customer; activation_code: string }>
      >('/api/v1/customers', body),
    ),
  update: (id: string, body: Partial<Customer>) =>
    getData(http.patch<ApiEnvelope<Customer>>(`/api/v1/customers/${id}`, body)),
  regenerateActivation: (id: string) =>
    getData(
      http.post<
        ApiEnvelope<{ customer: Customer; activation_code: string }>
      >(`/api/v1/customers/${id}/activation-code`),
    ),
}

export const productsApi = {
  list: (params: Query = {}) =>
    getPage<PolicyProduct>(
      http.get<PaginatedEnvelope<PolicyProduct>>('/api/v1/products', {
        params,
      }),
    ),
  create: (body: Partial<PolicyProduct> & {
    code: string
    name: string
    policy_type: PolicyProduct['policy_type']
    coverage_amount: string
    base_premium: string
    duration_days: number
  }) =>
    getData(
      http.post<ApiEnvelope<PolicyProduct>>('/api/v1/products', body),
    ),
  update: (id: string, body: Partial<PolicyProduct>) =>
    getData(
      http.patch<ApiEnvelope<PolicyProduct>>(`/api/v1/products/${id}`, body),
    ),
  listVersions: (productId: string) =>
    getData(
      http.get<ApiEnvelope<PolicyProductVersion[]>>(
        `/api/v1/products/${productId}/versions`,
      ),
    ),
}

export const policiesApi = {
  list: (params: Query = {}) =>
    getPage<Policy>(
      http.get<PaginatedEnvelope<Policy>>('/api/v1/policies', { params }),
    ),
  get: (id: string) =>
    getData(http.get<ApiEnvelope<Policy>>(`/api/v1/policies/${id}`)),
  issue: (body: {
    customer_id: string
    product_id: string
    coverage_amount?: string
    premium_amount?: string
    duration_days?: number
    override_notes?: string
  }) =>
    getData(http.post<ApiEnvelope<Policy>>('/api/v1/policies', body)),
  cancel: (id: string, cancellation_reason: string) =>
    getData(
      http.post<ApiEnvelope<Policy>>(`/api/v1/policies/${id}/cancel`, {
        cancellation_reason,
      }),
    ),
  renew: (id: string) =>
    getData(http.post<ApiEnvelope<Policy>>(`/api/v1/policies/${id}/renew`)),
  listEndorsements: (policyId: string) =>
    getPage<PolicyEndorsement>(
      http.get<PaginatedEnvelope<PolicyEndorsement>>(
        `/api/v1/policies/${policyId}/endorsements`,
      ),
    ),
  createEndorsement: (
    policyId: string,
    payload: {
      new_coverage_amount?: string
      new_duration_days?: number
      new_end_date?: string
      reason: string
    },
  ) =>
    getData(
      http.post<ApiEnvelope<PolicyEndorsement>>(
        `/api/v1/policies/${policyId}/endorsements`,
        payload,
      ),
    ),
  downloadCertificatePdf: async (policyId: string, policyNumber: string) => {
    const response = await http.get<Blob>(
      `/api/v1/policies/${policyId}/certificate.pdf`,
      { responseType: 'blob' },
    )
    downloadBlob(response.data, `${policyNumber}-certificate.pdf`)
  },
}

export const paymentsApi = {
  execute: (policyId: string, outcome: 'SUCCESS' | 'FAILED') =>
    getData(
      http.post<ApiEnvelope<PremiumPayment>>(
        `/api/v1/payments/policies/${policyId}/execute`,
        { outcome },
      ),
    ),
  list: (policyId: string, params: Query = {}) =>
    getPage<PremiumPayment>(
      http.get<PaginatedEnvelope<PremiumPayment>>(
        `/api/v1/payments/policies/${policyId}`,
        { params },
      ),
    ),
  receipt: (paymentId: string) =>
    getData(
      http.get<ApiEnvelope<PaymentReceipt>>(
        `/api/v1/payments/${paymentId}/receipt`,
      ),
    ),
  downloadReceiptPdf: async (paymentId: string, transactionRef: string) => {
    const response = await http.get<Blob>(
      `/api/v1/payments/${paymentId}/receipt.pdf`,
      { responseType: 'blob' },
    )
    downloadBlob(response.data, `${transactionRef}-receipt.pdf`)
  },
}

export const claimsApi = {
  list: async (params: Query = {}): Promise<Page<Claim>> => {
    const page = await getPage<ClaimApiDTO>(
      http.get<PaginatedEnvelope<ClaimApiDTO>>('/api/v1/claims', { params }),
    )
    return { ...page, items: page.items.map(normalizeClaim) }
  },
  get: async (id: string): Promise<Claim> =>
    normalizeClaim(
      await getData(http.get<ApiEnvelope<ClaimApiDTO>>(`/api/v1/claims/${id}`)),
    ),
  submit: async (body: {
    policy_id: string
    incident_at: string
    claimed_amount: string
    reason: string
  }): Promise<Claim> =>
    normalizeClaim(
      await getData(
        http.post<ApiEnvelope<ClaimApiDTO>>('/api/v1/claims', body),
      ),
    ),
  reassign: async (id: string, assigned_agent_id: string): Promise<Claim> =>
    normalizeClaim(
      await getData(
        http.post<ApiEnvelope<ClaimApiDTO>>(
          `/api/v1/claims/${id}/reassign`,
          { assigned_agent_id },
        ),
      ),
    ),
  adjudicate: async (
    id: string,
    body: {
      review_status: 'UNDER_REVIEW' | 'APPROVED' | 'PARTIALLY_APPROVED' | 'REJECTED'
      approved_amount?: string
      reviewer_remarks?: string
    },
  ): Promise<Claim> =>
    normalizeClaim(
      await getData(
        http.patch<ApiEnvelope<ClaimApiDTO>>(
          `/api/v1/claims/${id}/adjudicate`,
          body,
        ),
      ),
    ),
}

export const documentsApi = {
  list: (params: Query = {}) =>
    getPage<DocumentRecord>(
      http.get<PaginatedEnvelope<DocumentRecord>>('/api/v1/documents', {
        params,
      }),
    ),
  upload: (body: {
    customer_id: string
    document_type: 'KYC_ID' | 'CLAIM_EVIDENCE'
    claim_id?: string
    file: File
  }) => {
    const form = new FormData()
    form.append('customer_id', body.customer_id)
    form.append('document_type', body.document_type)
    if (body.claim_id) form.append('claim_id', body.claim_id)
    form.append('file', body.file)
    return getData(
      http.post<ApiEnvelope<DocumentRecord>>('/api/v1/documents', form),
    )
  },
  verify: (
    id: string,
    verification_status: 'VERIFIED' | 'REJECTED',
    notes?: string,
  ) =>
    getData(
      http.patch<ApiEnvelope<DocumentRecord>>(
        `/api/v1/documents/${id}/verify`,
        { verification_status, notes },
      ),
    ),
  download: (id: string) =>
    http.get<Blob>(`/api/v1/documents/${id}/download`, {
      responseType: 'blob',
    }),
}

export const reportsApi = {
  dashboard: (months = 6) =>
    getData(
      http.get<ApiEnvelope<DashboardSummary>>(
        '/api/v1/reports/dashboard',
        { params: { months } },
      ),
    ),
  exportPaymentsCsv: async (params: Query) => {
    const response = await http.get<Blob>(
      '/api/v1/reports/exports/payments.csv',
      { params, responseType: 'blob' },
    )
    downloadBlob(response.data, 'payments.csv')
  },
  exportClaimsCsv: async (params: Query) => {
    const response = await http.get<Blob>(
      '/api/v1/reports/exports/claims.csv',
      { params, responseType: 'blob' },
    )
    downloadBlob(response.data, 'claims.csv')
  },
}

export const notificationsApi = {
  list: async (params: Query = {}): Promise<NotificationPage> => {
    const response = await http.get<{
      data: NotificationItem[]
      meta: NotificationMeta
    }>('/api/v1/notifications', { params })
    return { items: response.data.data, meta: response.data.meta }
  },
  markRead: (id: string) =>
    getData(
      http.patch<ApiEnvelope<NotificationItem>>(
        `/api/v1/notifications/${id}/read`,
      ),
    ),
  markAllRead: () =>
    getData(
      http.post<ApiEnvelope<{ updated_count: number }>>(
        '/api/v1/notifications/read-all',
      ),
    ),
}

export const auditApi = {
  list: (params: Query = {}) =>
    getPage<AuditLog>(
      http.get<PaginatedEnvelope<AuditLog>>('/api/v1/audit-logs', {
        params,
      }),
    ),
}
