# FinPilot Project Plan

## 1. Scope & Phases
FinPilot is an MCA major project personal finance platform built with Django 5.2 LTS, PostgreSQL, Django Templates, HTMX, Tailwind CSS, and Chart.js.
- **Phase 1 (Complete):** Authentication, onboarding baseline, transactions ledger, category management, monthly budgets, recurring items, and cashflow dashboard.
- **Phase 2A (Complete):** Debt & Loans (`/debt/`, `/debt/compare/`), Goals & Emergency Fund (`/goals/`), Investments & 3-scenario SIP projections (`/investments/`), and Net Worth dashboard integration.
- **Phase 2B (Planned):** Salary Allocation waterfall, Forecasting, and Insights.

## 2. Architecture & Isolation Rules
- **Pure-Python Financial Math:** All formulas live exclusively in `planning/calculators/` (`basic.py`, `loans.py`, `growth.py`, `goals.py`) using `Decimal` (`ROUND_HALF_UP` to 2 decimal places) with zero Django imports.
- **ORM Aggregation Separation:** Querying and aggregation live in `finance/services.py`; views and templates contain no formulas.
- **Strict User Isolation:** Every queryset is filtered by `request.user`, every object lookup uses `get_object_or_404` on a user-scoped queryset, and forms restrict relational choices to the current user.

## 3. Ledger, Transfer & Net Worth Rules
- All transaction amounts are stored positive; `kind` (`income`, `expense`, `transfer`) determines direction.
- Transfers require `category=None` and **exactly one** target FK (`loan`, `goal`, or `investment`), enforced in `Transaction.clean()` and a PostgreSQL `CheckConstraint`.
- **Cash balance:** `opening_balance + all income - all expense - all transfers`.
- **Savings rate:** `(income - spending) / income * 100`, where `spending = expenses + loan interest_paid` (principal repayment is a transfer, not spending).
- **Net worth:** `cash_balance + total_goal_saved + total_investment_value - total_loan_outstanding`.

## 4. Loan Repayment Convention
- Monthly compounding at `(annual_rate / 100) / 12` with end-of-month payments.
- `apply_repayments()` processes chronological transfers assuming **one repayment per month**: each repayment covers `outstanding * rate / 12` as interest first, then reduces principal (never below 0).

## 5. Phase 2B Salary Allocation Waterfall
1. Essential fixed obligations & recurring bills
2. Minimum debt/EMI commitments
3. Emergency fund & goal contributions
4. Long-term investment SIPs
5. Discretionary lifestyle budgets

## 6. Engineering Rules (`AGENTS.md`)
- No new dependencies without explicit approval; keep codebase lean and reuse shared templates/components.
- One feature per commit; run `ruff check .` and `python manage.py test` before committing.
