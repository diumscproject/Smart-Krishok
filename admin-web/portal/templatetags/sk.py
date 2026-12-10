"""Display helpers. Money is formatted from its string form via Decimal, never float."""
from decimal import Decimal, InvalidOperation

from django import template
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime

register = template.Library()


@register.filter
def money(value):
    """'1350.00' -> '৳ 1,350.00'. Empty / None -> '—'."""
    if value is None or value == "":
        return "—"
    try:
        d = Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return str(value)
    return f"৳ {d:,.2f}"


@register.filter
def dt(value):
    """ISO-8601 string from the API -> local (Dhaka) datetime, for use with |date."""
    if not value:
        return None
    if hasattr(value, "tzinfo"):
        parsed = value
    else:
        parsed = parse_datetime(str(value))
        if parsed is None:
            return parse_date(str(value))
    if timezone.is_naive(parsed):
        parsed = timezone.make_aware(parsed, timezone.utc)
    return timezone.localtime(parsed)


@register.filter
def get(mapping, key):
    try:
        return mapping.get(key)
    except AttributeError:
        return None


@register.filter
def status_class(value):
    v = str(value or "").upper()
    if v in ("PAID", "FULFILLED", "COMPLETED", "AUTHORIZED", "ACTIVE", "OK", "PASS", "SENT", "DEBITED"):
        return "ok"
    if v in ("REJECTED", "FAILED", "FAIL", "BLOCKED", "SUSPENDED", "REVOKED", "CANCELLED", "ERROR", "CLOSED"):
        return "bad"
    if v in ("PENDING", "PENDING_PAYMENT", "PAYMENT_PROCESSING", "PENDING_RECONCILIATION", "INITIATED",
             "DRAFT", "SKIPPED", "QUEUED"):
        return "warn"
    return "neutral"


@register.filter
def humanize_code(value):
    return str(value or "").replace("_", " ").title()
