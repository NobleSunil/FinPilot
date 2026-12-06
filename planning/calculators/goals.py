"""Pure-Python goal planning and emergency fund calculators.

Conventions:
- Monthly compounding at monthly rate = (annual_rate_pct / 100) / 12.
- Monthly goal contributions are made at the END of each month.
- Monetary values are Decimal rounded with ROUND_HALF_UP to 2 decimal places.
"""

from decimal import ROUND_HALF_UP, Decimal

TWO_PLACES = Decimal("0.01")
HUNDRED = Decimal("100")
TWELVE = Decimal("12")
ZERO = Decimal("0.00")


def _to_decimal(value: Decimal | int | str) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value))


def _round(value: Decimal) -> Decimal:
    return value.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def required_monthly(
    target: Decimal | int | str,
    current: Decimal | int | str,
    months: int,
    annual_rate_pct: Decimal | int | str = 0,
) -> Decimal | None:
    """Monthly end-of-month contribution needed to reach target in `months`."""
    tgt = _to_decimal(target)
    cur = _to_decimal(current)
    if cur >= tgt:
        return ZERO
    if months <= 0:
        return None
    r = (_to_decimal(annual_rate_pct) / HUNDRED) / TWELVE
    if r == ZERO:
        return _round((tgt - cur) / Decimal(months))
    factor = (Decimal("1") + r) ** months
    fv_current = cur * factor
    if fv_current >= tgt:
        return ZERO
    needed_fv = tgt - fv_current
    return _round((needed_fv * r) / (factor - Decimal("1")))


def months_to_goal(
    target: Decimal | int | str,
    current: Decimal | int | str,
    monthly: Decimal | int | str,
    annual_rate_pct: Decimal | int | str = 0,
    max_months: int = 1200,
) -> int | None:
    """Whole months required to reach target with end-of-month contributions."""
    tgt = _to_decimal(target)
    bal = _to_decimal(current)
    if bal >= tgt:
        return 0
    pmt = _to_decimal(monthly)
    if pmt <= ZERO:
        return None
    r = (_to_decimal(annual_rate_pct) / HUNDRED) / TWELVE
    for month in range(1, max_months + 1):
        bal = (bal * (Decimal("1") + r)) + pmt
        if bal >= tgt:
            return month
    return None


def emergency_coverage_months(
    saved: Decimal | int | str,
    avg_monthly_essential: Decimal | int | str,
) -> Decimal:
    """Months of essential expenses covered by emergency savings."""
    essential = _to_decimal(avg_monthly_essential)
    sav = _to_decimal(saved)
    if essential <= ZERO or sav <= ZERO:
        return ZERO
    return _round(sav / essential)


def emergency_target(
    avg_monthly_essential: Decimal | int | str,
    months: int,
) -> Decimal:
    """Suggested emergency fund target = avg_monthly_essential * months."""
    essential = _to_decimal(avg_monthly_essential)
    if essential <= ZERO or months <= 0:
        return ZERO
    return _round(essential * Decimal(months))
