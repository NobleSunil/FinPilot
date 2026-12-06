"""Pure-Python investment growth calculators.

Conventions:
- Monthly compounding at monthly rate = (annual_rate_pct / 100) / 12.
- SIP contributions occur at the END of each month.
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


def fv_lump(
    amount: Decimal | int | str,
    annual_rate_pct: Decimal | int | str,
    months: int,
) -> Decimal:
    """Future value of a lump sum compounded monthly over `months`."""
    amt = _to_decimal(amount)
    if amt <= ZERO:
        return ZERO
    if months <= 0:
        return _round(amt)
    r = (_to_decimal(annual_rate_pct) / HUNDRED) / TWELVE
    if r == ZERO:
        return _round(amt)
    return _round(amt * ((Decimal("1") + r) ** months))


def fv_sip(
    monthly: Decimal | int | str,
    annual_rate_pct: Decimal | int | str,
    months: int,
) -> Decimal:
    """Future value of end-of-month SIP contributions compounded monthly."""
    pmt = _to_decimal(monthly)
    if pmt <= ZERO or months <= 0:
        return ZERO
    r = (_to_decimal(annual_rate_pct) / HUNDRED) / TWELVE
    if r == ZERO:
        return _round(pmt * Decimal(months))
    factor = ((Decimal("1") + r) ** months) - Decimal("1")
    return _round(pmt * (factor / r))


def scenarios(
    monthly: Decimal | int | str,
    base_rate_pct: Decimal | int | str,
    months: int,
) -> dict:
    """Project conservative (base-2), moderate (base), optimistic (base+2) SIP values."""
    base = _to_decimal(base_rate_pct)
    two = Decimal("2")
    rates = {
        "conservative": max(ZERO, base - two),
        "moderate": max(ZERO, base),
        "optimistic": max(ZERO, base + two),
    }
    return {
        key: {
            "rate_pct": _round(rate),
            "value": fv_sip(monthly, rate, months),
        }
        for key, rate in rates.items()
    }


def gain_pct(invested: Decimal | int | str, value: Decimal | int | str) -> Decimal:
    """Return percentage gain or loss relative to invested capital."""
    inv = _to_decimal(invested)
    val = _to_decimal(value)
    if inv <= ZERO:
        return ZERO
    return _round(((val - inv) / inv) * HUNDRED)
