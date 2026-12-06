# FinPilot Project Plan

## 1. Scope & Architecture
FinPilot is an MCA major project personal finance platform built with Django 5.2 LTS, PostgreSQL, Django Templates, HTMX, Tailwind CSS, and Chart.js.
- **Phase 1 (Implemented):** Authentication, onboarding baseline, ledger transactions (`income`, `expense`, `transfer` choice), category management, monthly budgets, recurring items, and cashflow dashboard.
- **Phase 2 (Planned):** Salary Allocation, Debt & EMI payoff, Investments, Goals & Savings, Forecasting, and Insights.

## 2. v2 Key Decisions
- **Pure-Python Financial Math:** All formulas reside exclusively in `planning/calculators/` using `Decimal` with `ROUND_HALF_UP` to 2 decimal places and zero Django imports.
- **ORM Aggregation Separation:** Querying and aggregation live in `finance/services.py`; views and templates contain no financial formulas.
- **Strict User Isolation:** Every queryset is filtered by `request.user`, every object lookup uses `get_object_or_404` on a user-scoped queryset, and forms restrict category choices to the current user and matching kind.
- **Middleware-Free Onboarding:** Access gating uses `@onboarding_required` / `OnboardingRequiredMixin` instead of custom middleware.

## 3. Ledger & Transfer Rule
- All transaction amounts are stored positive in `DecimalField(max_digits=14, decimal_places=2)`; `kind` determines direction.
- Transfers are `Transaction` rows with `kind="transfer"` and are never counted as expenses.
- Balances are never duplicated across tables; cash balance is derived from `opening_balance + total_income - total_expense`.

## 4. Phase 2 Salary Allocation Waterfall
When Phase 2 is added, monthly net income will be allocated in strict order:
1. Essential fixed obligations & recurring bills
2. Minimum debt/EMI commitments
3. Emergency fund & goal contributions
4. Long-term investment SIPs
5. Discretionary lifestyle budgets

## 5. Engineering Rules (`AGENTS.md` Summary)
- No new dependencies in `requirements*.txt` without explicit approval.
- Keep codebase lean: no unused files, functions, templates, or placeholder pages.
- Share base layouts, partials, form templates, and UI components.
- One feature per commit; run `ruff check .` and `python manage.py test` before every commit.
- Explain changes in plain English.
