from datetime import datetime
from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    LongTable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.models import (
    Customer,
    Policy,
    PolicyEndorsement,
    PolicyProductVersion,
    PremiumPayment,
)
from app.services.policy_service import ensure_utc, get_effective_status

_INK = colors.HexColor("#183153")
_MUTED = colors.HexColor("#526174")
_ACCENT = colors.HexColor("#2563EB")
_PALE = colors.HexColor("#EFF6FF")
_GRID = colors.HexColor("#D7E0EA")


def _styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    return {
        "brand": ParagraphStyle(
            "CoverlyBrand",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=10,
            textColor=_ACCENT,
            spaceAfter=4,
        ),
        "title": ParagraphStyle(
            "DocumentTitle",
            parent=base["Title"],
            fontName="Helvetica-Bold",
            fontSize=20,
            leading=24,
            textColor=_INK,
            alignment=TA_CENTER,
            spaceAfter=10,
        ),
        "status": ParagraphStyle(
            "PolicyStatus",
            parent=base["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=12,
            textColor=colors.HexColor("#166534"),
            alignment=TA_CENTER,
            spaceAfter=12,
        ),
        "section": ParagraphStyle(
            "SectionHeading",
            parent=base["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=12,
            leading=15,
            textColor=_INK,
            spaceBefore=10,
            spaceAfter=6,
        ),
        "label": ParagraphStyle(
            "FieldLabel",
            parent=base["BodyText"],
            fontName="Helvetica-Bold",
            fontSize=8,
            leading=11,
            textColor=_MUTED,
        ),
        "value": ParagraphStyle(
            "FieldValue",
            parent=base["BodyText"],
            fontName="Helvetica",
            fontSize=9,
            leading=12,
            textColor=_INK,
        ),
        "small": ParagraphStyle(
            "SmallText",
            parent=base["BodyText"],
            fontName="Helvetica",
            fontSize=7,
            leading=9,
            textColor=_INK,
        ),
        "table_header": ParagraphStyle(
            "TableHeader",
            parent=base["BodyText"],
            fontName="Helvetica-Bold",
            fontSize=7,
            leading=9,
            textColor=colors.white,
        ),
    }


def _paragraph(value: object, style: ParagraphStyle) -> Paragraph:
    return Paragraph(escape(str(value)), style)


def _timestamp(value: datetime | None) -> str:
    if value is None:
        return "Not available"
    return ensure_utc(value).strftime("%Y-%m-%d %H:%M:%S UTC")


def _money(value) -> str:
    return f"INR {Decimal(str(value)):,.2f}"


def _summary_table(rows, styles: dict[str, ParagraphStyle]) -> Table:
    data = [
        [_paragraph(label, styles["label"]), _paragraph(value, styles["value"])]
        for label, value in rows
    ]
    table = Table(data, colWidths=[43 * mm, 127 * mm], hAlign="LEFT")
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.white),
                ("LINEBELOW", (0, 0), (-1, -1), 0.35, _GRID),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    return table


def _build_pdf(story, title: str) -> BytesIO:
    output = BytesIO()
    document = SimpleDocTemplate(
        output,
        pagesize=A4,
        rightMargin=20 * mm,
        leftMargin=20 * mm,
        topMargin=17 * mm,
        bottomMargin=17 * mm,
        title=title,
        author="Coverly Insurance",
    )
    document.build(story)
    output.seek(0)
    return output


def generate_policy_certificate_pdf(
    policy: Policy,
    product_version: PolicyProductVersion,
    customer: Customer,
    endorsements: list[PolicyEndorsement],
) -> BytesIO:
    styles = _styles()
    status = get_effective_status(policy)
    if status == "EXPIRED":
        styles["status"].textColor = colors.HexColor("#92400E")
    elif status == "CANCELLED":
        styles["status"].textColor = colors.HexColor("#B91C1C")
    effective_end = policy.end_date
    if (
        policy.status.value == "CANCELLED"
        and policy.cancelled_at is not None
        and policy.end_date is not None
    ):
        effective_end = min(
            ensure_utc(policy.end_date), ensure_utc(policy.cancelled_at)
        )

    if policy.start_date is None or effective_end is None:
        coverage_window = "No coverage commenced"
    else:
        coverage_window = (
            f"[{_timestamp(policy.start_date)}, {_timestamp(effective_end)})"
        )

    product_name = product_version.product.name
    product_label = (
        f"{product_name} (Version {product_version.version_number})"
    )
    story = [
        _paragraph("COVERLY  |  INSURANCE MANAGEMENT", styles["brand"]),
        Spacer(1, 3 * mm),
        _paragraph("POLICY CERTIFICATE", styles["title"]),
        _paragraph(status, styles["status"]),
        _summary_table(
            [
                ("Policy number", policy.policy_number),
                ("Policy status", status),
                ("Product", product_label),
                ("Customer", customer.name),
                ("Customer email", customer.email),
                ("Coverage window (UTC)", coverage_window),
                ("Coverage amount", _money(policy.coverage_amount)),
                ("Premium", _money(policy.premium_amount)),
                ("Duration", f"{policy.duration_days} days"),
            ],
            styles,
        ),
        Spacer(1, 5 * mm),
        _paragraph("Endorsement history", styles["section"]),
    ]

    if endorsements:
        header = [
            _paragraph(label, styles["table_header"])
            for label in ("Endorsement", "Effective (UTC)", "Type", "Updated terms / reason")
        ]
        data = [header]
        for endorsement in sorted(
            endorsements,
            key=lambda row: (ensure_utc(row.effective_at), row.created_at, row.id),
        ):
            terms = endorsement.new_terms
            summary = (
                f"Coverage: {_money(terms['coverage_amount'])}<br/>"
                f"End: {_timestamp(datetime.fromisoformat(terms['end_date']))}; "
                f"{terms['duration_days']} days<br/>"
                f"Reason: {escape(endorsement.reason)}"
            )
            data.append(
                [
                    _paragraph(endorsement.endorsement_number, styles["small"]),
                    _paragraph(_timestamp(endorsement.effective_at), styles["small"]),
                    _paragraph(endorsement.endorsement_type, styles["small"]),
                    Paragraph(summary, styles["small"]),
                ]
            )
        history = LongTable(
            data,
            colWidths=[31 * mm, 36 * mm, 31 * mm, 72 * mm],
            repeatRows=1,
            hAlign="LEFT",
        )
        history.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), _INK),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, _PALE]),
                    ("GRID", (0, 0), (-1, -1), 0.4, _GRID),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 5),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                    ("TOPPADDING", (0, 0), (-1, -1), 6),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        story.append(history)
    else:
        story.append(_paragraph("No endorsements recorded.", styles["value"]))

    story.extend(
        [
            Spacer(1, 8 * mm),
            _paragraph(
                "This certificate reflects the policy terms and status at the time it was generated.",
                styles["small"],
            ),
        ]
    )
    return _build_pdf(story, f"Policy Certificate {policy.policy_number}")


def generate_payment_receipt_pdf(
    payment: PremiumPayment,
    policy: Policy,
    customer: Customer,
) -> BytesIO:
    styles = _styles()
    story = [
        _paragraph("COVERLY  |  INSURANCE MANAGEMENT", styles["brand"]),
        Spacer(1, 3 * mm),
        _paragraph("PAYMENT RECEIPT", styles["title"]),
        _paragraph("PAID", styles["status"]),
        _summary_table(
            [
                ("Transaction reference", payment.transaction_ref),
                ("Payment status", payment.payment_status.value),
                ("Amount received", _money(payment.amount)),
                ("Payment date (UTC)", _timestamp(payment.payment_date)),
                ("Policy number", policy.policy_number),
                ("Customer", customer.name),
                ("Customer email", customer.email),
            ],
            styles,
        ),
        Spacer(1, 8 * mm),
        _paragraph(
            "Thank you. This receipt confirms the premium payment shown above.",
            styles["small"],
        ),
    ]
    return _build_pdf(story, f"Payment Receipt {payment.transaction_ref}")
