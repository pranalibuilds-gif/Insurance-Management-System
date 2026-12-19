export type UserRole = 'ADMIN' | 'AGENT' | 'CUSTOMER'
export type KycStatus = 'PENDING' | 'VERIFIED' | 'REJECTED'
export type PolicyType = 'HEALTH' | 'AUTO' | 'LIFE' | 'PROPERTY'
export type PolicyStatus = 'PENDING_PAYMENT' | 'ACTIVE' | 'CANCELLED'
export type EffectivePolicyStatus = PolicyStatus | 'EXPIRED'
export type PaymentStatus = 'PAID' | 'FAILED'
export type ClaimAssignmentStatus = 'UNASSIGNED' | 'ASSIGNED'
export type ClaimReviewStatus =
  | 'SUBMITTED'
  | 'UNDER_REVIEW'
  | 'APPROVED'
  | 'PARTIALLY_APPROVED'
  | 'REJECTED'
export type DocumentType = 'KYC_ID' | 'CLAIM_EVIDENCE'
export type VerificationStatus = 'PENDING' | 'VERIFIED' | 'REJECTED'

export interface User {
  id: string
  name: string
  email: string
  role: UserRole
  is_active: boolean
  created_at: string
}

export interface Session {
  user: User
  access_token: string
  refresh_token: string
}

export interface Customer {
  id: string
  user_id: string | null
  assigned_agent_id: string | null
  name: string
  email: string
  dob: string | null
  phone: string | null
  address: string | null
  kyc_status: KycStatus
  created_at: string
}

export interface PolicyProduct {
  id: string
  code: string
  name: string
  policy_type: PolicyType
  description: string | null
  coverage_amount: string
  base_premium: string
  duration_days: number
  is_active: boolean
  created_at: string
}

export interface PolicyProductVersion {
  id: string
  product_id: string
  version_number: number
  policy_type: PolicyType
  coverage_amount: string
  base_premium: string
  duration_days: number
  is_current: boolean
  created_by_user_id: string | null
  created_at: string
}

export interface Policy {
  id: string
  policy_number: string
  customer_id: string
  product_id: string
  product_version_id: string
  product_version_number: number
  renewed_from_policy_id: string | null
  policy_type: PolicyType
  coverage_amount: string
  premium_amount: string
  duration_days: number
  override_notes: string | null
  status: PolicyStatus
  effective_status: EffectivePolicyStatus
  start_date: string | null
  end_date: string | null
  cancelled_at: string | null
  remaining_coverage: string
  created_at: string
}

export interface PolicyTerms {
  coverage_amount: string
  end_date: string
  duration_days: number
}

export interface PolicyEndorsement {
  id: string
  endorsement_number: string
  policy_id: string
  endorsement_type: 'COVERAGE_CHANGE' | 'DURATION_EXTENSION' | 'COMBINED'
  previous_terms: PolicyTerms
  new_terms: PolicyTerms
  reason: string
  effective_at: string
  created_by_user_id: string
  created_at: string
}

export interface PremiumPayment {
  id: string
  policy_id: string
  transaction_ref: string
  amount: string
  payment_status: PaymentStatus
  payment_date: string
  initiated_by_user_id: string
  created_at: string
}

export interface PaymentReceipt {
  transaction_ref: string
  amount: string
  currency: 'INR'
  payment_date: string
  policy_number: string
  policy_type: PolicyType
  customer_name: string
  customer_email: string
}

export interface ClaimPolicySummary {
  id: string
  policy_number: string
  policy_type: PolicyType
  status: PolicyStatus
  effective_status: EffectivePolicyStatus
  coverage_amount: string
  remaining_coverage: string
  start_date: string | null
  end_date: string | null
  cancelled_at: string | null
}

export interface PortfolioClaimCustomer {
  id: string
  name: string
  email: string
  dob: string | null
  phone: string | null
  address: string | null
  kyc_status: KycStatus
  assigned_agent_id: string | null
}

export interface ReassignedClaimCustomer {
  id: string
  name: string
  email: string
  phone: string | null
}

interface ClaimFields {
  id: string
  claim_number: string
  policy_id: string
  policy: ClaimPolicySummary
  incident_at: string
  claimed_amount: string
  approved_amount: string | null
  reason: string
  assignment_status: ClaimAssignmentStatus
  assigned_agent_id: string | null
  review_status: ClaimReviewStatus
  reviewer_remarks: string | null
  resolved_at: string | null
  created_at: string
}

export interface PortfolioClaim extends ClaimFields {
  scope: 'portfolio'
  customer: PortfolioClaimCustomer
}

export interface ReassignedClaim extends ClaimFields {
  scope: 'reassigned'
  customer: ReassignedClaimCustomer
}

export type Claim = PortfolioClaim | ReassignedClaim

export interface ClaimApiDTO extends ClaimFields {
  customer: PortfolioClaimCustomer | ReassignedClaimCustomer
}

function isPortfolioCustomer(
  customer: PortfolioClaimCustomer | ReassignedClaimCustomer,
): customer is PortfolioClaimCustomer {
  return 'kyc_status' in customer
}

export function normalizeClaim(dto: ClaimApiDTO): Claim {
  if (isPortfolioCustomer(dto.customer)) {
    return { ...dto, customer: dto.customer, scope: 'portfolio' }
  }
  return { ...dto, customer: dto.customer, scope: 'reassigned' }
}

export interface DocumentRecord {
  id: string
  customer_id: string
  claim_id: string | null
  document_type: DocumentType
  file_name: string
  mime_type: string
  file_size_bytes: number
  verification_status: VerificationStatus
  verified_by_user_id: string | null
  uploaded_at: string
}

export interface PaginationMeta {
  total: number
  page: number
  per_page: number
  pages: number
}

export interface ApiEnvelope<T> {
  data: T
}

export interface PaginatedEnvelope<T> extends ApiEnvelope<T[]> {
  meta: PaginationMeta
}

export interface DashboardSummary {
  total_customers: number
  policies_by_status: Record<EffectivePolicyStatus, number>
  total_cash_collected_inr: string
  total_claimed_inr: string
  total_approved_payout_inr: string
  claim_payout_ratio_percent: string
  open_claims_count: number
  monthly_cash_collections: Array<{
    month: string
    collected_amount: string
    payment_count: number
  }>
  claim_outcomes: Array<{
    status: 'APPROVED' | 'PARTIALLY_APPROVED' | 'REJECTED' | 'OPEN'
    count: number
    claimed_amount: string
    approved_amount: string
  }>
}

export interface AuditLog {
  id: string
  actor_user_id: string | null
  actor_role: UserRole | null
  action: string
  entity_type: string
  entity_id: string
  changes: Record<string, unknown>
  created_at: string
}

export interface NotificationItem {
  id: string
  event_type: string
  title: string
  message: string
  entity_type: string | null
  entity_id: string | null
  is_read: boolean
  read_at: string | null
  created_at: string
}

export interface NotificationMeta extends PaginationMeta {
  unread_count: number
}

export interface NotificationPage {
  items: NotificationItem[]
  meta: NotificationMeta
}

export interface Page<T> {
  items: T[]
  meta: PaginationMeta
}

export type Query = Record<
  string,
  string | number | boolean | null | undefined
>

export function formatInr(value: string | number): string {
  const amount = typeof value === 'string' ? Number(value) : value
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    maximumFractionDigits: 2,
  }).format(Number.isFinite(amount) ? amount : 0)
}

export function formatDate(value: string | null): string {
  if (!value) return '—'
  const parsed = new Date(value)
  return Number.isNaN(parsed.getTime())
    ? '—'
    : new Intl.DateTimeFormat('en-IN', {
        dateStyle: 'medium',
        timeZone: 'UTC',
      }).format(parsed)
}
