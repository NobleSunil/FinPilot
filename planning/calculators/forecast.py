"""Pure-Python net worth forecasting, inflation, and retirement calculators.

Simplifications documented by design:
- Net worth projection applies monthly returns on positive net worth balances only;
  loan interest is not modelled separately.
- Income and expense step up once per year at the start of years 2..N.
- Retirement corpus sums inflation-adjusted annual withdrawals discounted at the
  post-retirement return rate assuming start-of-year withdrawals.
"""

from decimal import ROUND_HALF_UP, Decimal

from planning.calculators.growth import fv_lump, fv_sip

TWO_PLACES = Decimal("0.01")
HUNDRED = Decimal("100")
TWELVE = Decimal("12")
ZERO = Decimal("0.00")


def _to_decimal(value: Decimal | int | str) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value))


def _round(value: Decimal) -> Decimal:
    return value.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def inflate(
    amount: Decimal | int | str,
    inflation_pct: Decimal | int | str,
    years: int,
) -> Decimal:
    """Compound an amount by annual inflation_pct over `years`."""
    amt = _to_decimal(amount)
    if years <= 0:
        return _round(amt)
    rate = _to_decimal(inflation_pct) / HUNDRED
    return _round(amt * ((Decimal("1") + rate) ** years))


def project_net_worth(
    start_net_worth: Decimal | int | str,
    monthly_income: Decimal | int | str,
    monthly_expense: Decimal | int | str,
    years: int,
    salary_growth_pct: Decimal | int | str,
    expense_growth_pct: Decimal | int | str,
    annual_return_pct: Decimal | int | str,
) -> list[dict]:
    """Project yearly net worth rows using monthly compounding on positive balances."""
    nw = _to_decimal(start_net_worth)
    inc = _to_decimal(monthly_income)
    exp = _to_decimal(monthly_expense)
    sal_g = _to_decimal(salary_growth_pct) / HUNDRED
    exp_g = _to_decimal(expense_growth_pct) / HUNDRED
    monthly_r = (_to_decimal(annual_return_pct) / HUNDRED) / TWELVE

    rows: list[dict] = []
    for year in range(1, max(0, years) + 1):
        if year > 1:
            inc = inc * (Decimal("1") + sal_g)
            exp = exp * (Decimal("1") + exp_g)
        for _ in range(12):
            if nw > ZERO and monthly_r > ZERO:
                nw = nw * (Decimal("1") + monthly_r)
            nw = nw + (inc - exp)
        rows.append(
            {
                "year": year,
                "income": _round(inc),
                "expense": _round(exp),
                "net_worth": _round(nw),
            }
        )
    return rows


def scenario_projections(
    start_net_worth: Decimal | int | str,
    monthly_income: Decimal | int | str,
    monthly_expense: Decimal | int | str,
    years: int,
    salary_growth_pct: Decimal | int | str,
    expense_growth_pct: Decimal | int | str,
    annual_return_pct: Decimal | int | str,
) -> dict:
    """Return conservative (return-2), moderate, and optimistic (return+2) projections."""
    base = _to_decimal(annual_return_pct)
    two = Decimal("2")
    rates = {
        "conservative": max(ZERO, base - two),
        "moderate": max(ZERO, base),
        "optimistic": max(ZERO, base + two),
    }
    return {
        key: {
            "rate_pct": _round(rate),
            "rows": project_net_worth(
                start_net_worth,
                monthly_income,
                monthly_expense,
                years,
                salary_growth_pct,
                expense_growth_pct,
                rate,
            ),
        }
        for key, rate in rates.items()
    }


def required_retirement_corpus(
    monthly_expense_at_retirement: Decimal | int | str,
    retirement_years: int,
    inflation_pct: Decimal | int | str,
    post_return_pct: Decimal | int | str,
) -> Decimal:
    """Compute present value at retirement of R years of start-of-year withdrawals."""
    annual_exp = _to_decimal(monthly_expense_at_retirement) * TWELVE
    inf_rate = _to_decimal(inflation_pct) / HUNDRED
    post_rate = _to_decimal(post_return_pct) / HUNDRED

    total = Decimal("0")
    for k in range(max(0, retirement_years)):
        numer = annual_exp * ((Decimal("1") + inf_rate) ** k)
        denom = (Decimal("1") + post_rate) ** k
        total += numer / denom
    return _round(total)


def retirement(
    current_monthly_expense: Decimal | int | str,
    current_age: int,
    retirement_age: int,
    retirement_years: int,
    inflation_pct: Decimal | int | str,
    pre_return_pct: Decimal | int | str,
    post_return_pct: Decimal | int | str,
    existing_savings: Decimal | int | str,
    monthly_contribution: Decimal | int | str,
) -> dict:
    """Compute retirement corpus target, projected corpus, gap, and extra monthly needed."""
    if retirement_age <= current_age:
        raise ValueError("retirement_age must be greater than current_age.")
    if retirement_years <= 0:
        raise ValueError("retirement_years must be positive.")

    years_to_retire = retirement_age - current_age
    months = years_to_retire * 12

    exp_at_ret_monthly = inflate(current_monthly_expense, inflation_pct, years_to_retire)
    corpus_req = required_retirement_corpus(
        exp_at_ret_monthly,
        retirement_years,
        inflation_pct,
        post_return_pct,
    )

    projected = _round(
        fv_lump(existing_savings, pre_return_pct, months)
        + fv_sip(monthly_contribution, pre_return_pct, months)
    )
    gap = max(ZERO, _round(corpus_req - projected))

    extra_needed = ZERO
    if gap > ZERO and months > 0:
        r = (_to_decimal(pre_return_pct) / HUNDRED) / TWELVE
        if r == ZERO:
            sip_factor = Decimal(months)
        else:
            sip_factor = (((Decimal("1") + r) ** months) - Decimal("1")) / r
        extra_needed = _round(gap / sip_factor)

    return {
        "years_to_retire": years_to_retire,
        "expense_at_retirement_monthly": exp_at_ret_monthly,
        "corpus_required": corpus_req,
        "projected_corpus": projected,
        "gap": gap,
        "extra_monthly_needed": extra_needed,
        "on_track": gap <= ZERO,
    }
