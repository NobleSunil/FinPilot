from decimal import ROUND_HALF_UP, Decimal

TWO_PLACES = Decimal("0.01")
HUNDRED = Decimal("100")


def _to_decimal(value: Decimal | int | str) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value))


def _round(value: Decimal) -> Decimal:
    return value.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def savings_rate(income: Decimal | int | str, expense: Decimal | int | str) -> Decimal:
    """Return savings rate as a percentage rounded to 2 decimal places."""
    inc = _to_decimal(income)
    exp = _to_decimal(expense)
    if inc <= Decimal("0"):
        return Decimal("0.00")
    return _round(((inc - exp) / inc) * HUNDRED)


def budget_utilisation(spent: Decimal | int | str, limit: Decimal | int | str) -> Decimal:
    """Return budget utilisation percentage rounded to 2 decimal places."""
    spt = _to_decimal(spent)
    lim = _to_decimal(limit)
    if lim <= Decimal("0"):
        return Decimal("0.00")
    return _round((spt / lim) * HUNDRED)


def monthly_equivalent(amount: Decimal | int | str, frequency: str) -> Decimal:
    """Normalise a recurring amount (monthly/quarterly/yearly) to a monthly Decimal."""
    amt = _to_decimal(amount)
    divisors = {
        "monthly": Decimal("1"),
        "quarterly": Decimal("3"),
        "yearly": Decimal("12"),
    }
    if frequency not in divisors:
        raise ValueError(f"Unsupported frequency: {frequency}")
    return _round(amt / divisors[frequency])


def mean_amount(values: list[Decimal | int | str]) -> Decimal:
    """Return arithmetic mean of values rounded to 2 decimal places (0.00 if empty)."""
    if not values:
        return Decimal("0.00")
    total = sum((_to_decimal(v) for v in values), Decimal("0.00"))
    return _round(total / Decimal(len(values)))
