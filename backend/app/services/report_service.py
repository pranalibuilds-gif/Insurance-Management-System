import csv
from datetime import date, datetime, time, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from io import StringIO

from sqlalchemy import and_, case, func, or_, select

from app.extensions import db
from app.models import Claim, Customer, Policy, PremiumPayment, User
from app.models.enums import (
    ClaimReviewStatus,
    PaymentStatus,
    PolicyStatus,
    UserRole,
)
from app.schemas.report_schema import sanitize_csv_cell
from app.utils.errors import ForbiddenError, UnprocessableEntityError

_POLICY_STATUS_KEYS = (
    PolicyStatus.PENDING_PAYMENT.value,
    PolicyStatus.ACTIVE.value,
    "EXPIRED",
    PolicyStatus.CANCELLED.value,
)
_CLAIM_OUTCOME_KEYS = (
    ClaimReviewStatus.APPROVED.value,
    ClaimReviewStatus.PARTIALLY_APPROVED.value,
    ClaimReviewStatus.REJECTED.value,
    "OPEN",
)
_ZERO = Decimal("0.00")


def _shift_month(month_start: date, offset: int) -> date:
    month_index = month_start.year * 12 + month_start.month - 1 + offset
    return date(month_index // 12, month_index % 12 + 1, 1)


def _money(value: Decimal | None) -> str:
    return f"{(value or _ZERO).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP):.2f}"


class ReportService:
    @staticmethod
    def export_payments_csv(filters: dict, actor_user: User) -> str:
        _require_csv_export_access(actor_user)
        from_at, to_exclusive = _export_bounds(filters)
        statement = (
            select(PremiumPayment, Policy, Customer)
            .join(PremiumPayment.policy)
            .join(Policy.customer)
        )
        if actor_user.role is UserRole.AGENT:
            statement = statement.where(
                Customer.assigned_agent_id == actor_user.id
            )

        payment_status = filters.get("payment_status")
        if payment_status == PaymentStatus.PAID.value:
            statement = statement.where(
                PremiumPayment.payment_status == PaymentStatus.PAID,
                PremiumPayment.payment_date >= from_at,
                PremiumPayment.payment_date < to_exclusive,
            )
        elif payment_status == PaymentStatus.FAILED.value:
            statement = statement.where(
                PremiumPayment.payment_status == PaymentStatus.FAILED,
                PremiumPayment.created_at >= from_at,
                PremiumPayment.created_at < to_exclusive,
            )
        else:
            statement = statement.where(
                or_(
                    and_(
                        PremiumPayment.payment_status == PaymentStatus.PAID,
                        PremiumPayment.payment_date >= from_at,
                        PremiumPayment.payment_date < to_exclusive,
                    ),
                    and_(
                        PremiumPayment.payment_status == PaymentStatus.FAILED,
                        PremiumPayment.created_at >= from_at,
                        PremiumPayment.created_at < to_exclusive,
                    ),
                )
            )
        statement = statement.order_by(
            PremiumPayment.created_at.desc(), PremiumPayment.id
        )
        rows = db.session.execute(statement).all()
        return _csv_document(
            (
                "transaction_ref",
                "policy_number",
                "customer_name",
                "customer_email",
                "payment_status",
                "amount_inr",
                "payment_date",
                "created_at",
            ),
            (
                (
                    payment.transaction_ref,
                    policy.policy_number,
                    customer.name,
                    customer.email,
                    payment.payment_status.value,
                    payment.amount,
                    _csv_timestamp(payment.payment_date),
                    _csv_timestamp(payment.created_at),
                )
                for payment, policy, customer in rows
            ),
        )

    @staticmethod
    def export_claims_csv(filters: dict, actor_user: User) -> str:
        _require_csv_export_access(actor_user)
        from_at, to_exclusive = _export_bounds(filters)
        statement = (
            select(Claim, Policy)
            .join(Claim.policy)
            .join(Policy.customer)
            .where(
                Claim.created_at >= from_at,
                Claim.created_at < to_exclusive,
            )
        )
        if actor_user.role is UserRole.AGENT:
            statement = statement.where(
                or_(
                    Customer.assigned_agent_id == actor_user.id,
                    Claim.assigned_agent_id == actor_user.id,
                )
            )
        statement = statement.order_by(Claim.created_at.desc(), Claim.id)
        rows = db.session.execute(statement).all()
        return _csv_document(
            (
                "claim_number",
                "policy_number",
                "assignment_status",
                "review_status",
                "claimed_amount_inr",
                "approved_amount_inr",
                "incident_at",
                "resolved_at",
                "created_at",
                "reason",
            ),
            (
                (
                    claim.claim_number,
                    policy.policy_number,
                    claim.assignment_status.value,
                    claim.review_status.value,
                    claim.claimed_amount,
                    claim.approved_amount,
                    _csv_timestamp(claim.incident_at),
                    _csv_timestamp(claim.resolved_at),
                    _csv_timestamp(claim.created_at),
                    claim.reason,
                )
                for claim, policy in rows
            ),
        )

    @staticmethod
    def get_dashboard_summary(
        actor_user: User, months: int = 6
    ) -> dict:
        if not actor_user.is_active or actor_user.role not in (
            UserRole.ADMIN,
            UserRole.AGENT,
        ):
            raise ForbiddenError("Administrator or Agent access is required.")
        if not isinstance(months, int) or not 1 <= months <= 24:
            raise UnprocessableEntityError(
                "months must be an integer between 1 and 24."
            )

        is_agent = actor_user.role is UserRole.AGENT
        total_customers_statement = select(func.count(Customer.id))
        if is_agent:
            total_customers_statement = total_customers_statement.where(
                Customer.assigned_agent_id == actor_user.id
            )
        total_customers = db.session.execute(
            total_customers_statement
        ).scalar_one()

        now = datetime.now(timezone.utc)
        effective_policy_status = case(
            (
                Policy.status == PolicyStatus.PENDING_PAYMENT,
                PolicyStatus.PENDING_PAYMENT.value,
            ),
            (
                Policy.status == PolicyStatus.CANCELLED,
                PolicyStatus.CANCELLED.value,
            ),
            (
                and_(
                    Policy.status == PolicyStatus.ACTIVE,
                    Policy.end_date <= now,
                ),
                "EXPIRED",
            ),
            else_=PolicyStatus.ACTIVE.value,
        )
        policies_statement = select(
            effective_policy_status.label("effective_status"),
            func.count(Policy.id),
        ).select_from(Policy)
        if is_agent:
            policies_statement = policies_statement.join(Policy.customer).where(
                Customer.assigned_agent_id == actor_user.id
            )
        policies_statement = policies_statement.group_by(
            effective_policy_status
        )
        policies_by_status = {status: 0 for status in _POLICY_STATUS_KEYS}
        for status, count in db.session.execute(policies_statement).all():
            policies_by_status[status] = count

        total_cash_statement = (
            select(func.coalesce(func.sum(PremiumPayment.amount), _ZERO))
            .select_from(PremiumPayment)
            .join(PremiumPayment.policy)
            .join(Policy.customer)
            .where(PremiumPayment.payment_status == PaymentStatus.PAID)
        )
        if is_agent:
            total_cash_statement = total_cash_statement.where(
                Customer.assigned_agent_id == actor_user.id
            )
        total_cash = db.session.execute(total_cash_statement).scalar_one()

        claim_outcome = case(
            (
                Claim.review_status == ClaimReviewStatus.APPROVED,
                ClaimReviewStatus.APPROVED.value,
            ),
            (
                Claim.review_status == ClaimReviewStatus.PARTIALLY_APPROVED,
                ClaimReviewStatus.PARTIALLY_APPROVED.value,
            ),
            (
                Claim.review_status == ClaimReviewStatus.REJECTED,
                ClaimReviewStatus.REJECTED.value,
            ),
            else_="OPEN",
        )
        claims_statement = (
            select(
                claim_outcome.label("outcome"),
                func.count(Claim.id),
                func.coalesce(func.sum(Claim.claimed_amount), _ZERO),
                func.coalesce(func.sum(Claim.approved_amount), _ZERO),
            )
            .select_from(Claim)
            .join(Claim.policy)
            .join(Policy.customer)
        )
        if is_agent:
            claims_statement = claims_statement.where(
                or_(
                    Customer.assigned_agent_id == actor_user.id,
                    Claim.assigned_agent_id == actor_user.id,
                )
            )
        claims_statement = claims_statement.group_by(claim_outcome)
        outcomes = {
            status: {
                "status": status,
                "count": 0,
                "claimed_amount": _ZERO,
                "approved_amount": _ZERO,
            }
            for status in _CLAIM_OUTCOME_KEYS
        }
        for status, count, claimed, approved in db.session.execute(
            claims_statement
        ).all():
            outcome = outcomes[status]
            outcome["count"] = count
            outcome["claimed_amount"] = claimed
            outcome["approved_amount"] = approved

        total_claimed = sum(
            (outcome["claimed_amount"] for outcome in outcomes.values()), _ZERO
        )
        total_approved = sum(
            (outcome["approved_amount"] for outcome in outcomes.values()), _ZERO
        )
        payout_ratio = (
            (total_approved * Decimal("100") / total_claimed).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            if total_claimed > _ZERO
            else _ZERO
        )

        current_month = date(now.year, now.month, 1)
        first_month = _shift_month(current_month, 1 - months)
        next_month = _shift_month(current_month, 1)
        period_start = datetime.combine(
            first_month, time.min, tzinfo=timezone.utc
        )
        period_end = datetime.combine(next_month, time.min, tzinfo=timezone.utc)

        month_expression = _utc_month_expression()
        monthly_statement = (
            select(
                month_expression.label("month"),
                func.coalesce(func.sum(PremiumPayment.amount), _ZERO),
                func.count(PremiumPayment.id),
            )
            .select_from(PremiumPayment)
            .join(PremiumPayment.policy)
            .join(Policy.customer)
            .where(
                PremiumPayment.payment_status == PaymentStatus.PAID,
                PremiumPayment.payment_date >= period_start,
                PremiumPayment.payment_date < period_end,
            )
            .group_by(month_expression)
        )
        if is_agent:
            monthly_statement = monthly_statement.where(
                Customer.assigned_agent_id == actor_user.id
            )
        monthly_totals = {
            month: (amount, count)
            for month, amount, count in db.session.execute(
                monthly_statement
            ).all()
        }
        monthly_cash_collections = []
        for offset in range(months):
            month_date = _shift_month(first_month, offset)
            month_key = month_date.strftime("%Y-%m")
            amount, count = monthly_totals.get(month_key, (_ZERO, 0))
            monthly_cash_collections.append(
                {
                    "month": month_key,
                    "collected_amount": _money(amount),
                    "payment_count": count,
                }
            )

        return {
            "total_customers": total_customers,
            "policies_by_status": policies_by_status,
            "total_cash_collected_inr": _money(total_cash),
            "total_claimed_inr": _money(total_claimed),
            "total_approved_payout_inr": _money(total_approved),
            "claim_payout_ratio_percent": _money(payout_ratio),
            "open_claims_count": outcomes["OPEN"]["count"],
            "monthly_cash_collections": monthly_cash_collections,
            "claim_outcomes": [
                {
                    **outcome,
                    "claimed_amount": _money(outcome["claimed_amount"]),
                    "approved_amount": _money(outcome["approved_amount"]),
                }
                for outcome in outcomes.values()
            ],
        }


def _require_csv_export_access(actor_user: User) -> None:
    if not actor_user.is_active or actor_user.role not in (
        UserRole.ADMIN,
        UserRole.AGENT,
    ):
        raise ForbiddenError("Administrator or Agent export access is required.")


def _export_bounds(filters: dict) -> tuple[datetime, datetime]:
    from_date = filters["from_date"]
    to_date = filters["to_date"]
    return (
        datetime.combine(from_date, time.min, tzinfo=timezone.utc),
        datetime.combine(
            to_date + timedelta(days=1), time.min, tzinfo=timezone.utc
        ),
    )


def _csv_timestamp(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def _csv_document(headers: tuple[str, ...], rows) -> str:
    output = StringIO(newline="")
    writer = csv.writer(output, dialect="excel", lineterminator="\r\n")
    writer.writerow(headers)
    for row in rows:
        writer.writerow(sanitize_csv_cell(value) for value in row)
    return output.getvalue()


def _utc_month_expression():
    dialect_name = db.session.get_bind().dialect.name
    if dialect_name == "sqlite":
        return func.strftime("%Y-%m", PremiumPayment.payment_date)
    if dialect_name == "postgresql":
        return func.to_char(
            func.timezone("UTC", PremiumPayment.payment_date), "YYYY-MM"
        )
    raise RuntimeError(
        f"Monthly collections are not supported for SQL dialect {dialect_name!r}."
    )
