# FinPilot Project Plan

## 1. Scope & Phases
FinPilot is an MCA major project personal finance platform built with Django 5.2 LTS, PostgreSQL, Django Templates, HTMX, Tailwind CSS, and Chart.js.
- **Phase 1 (Complete):** Authentication, onboarding baseline, transactions ledger, category management, monthly budgets, recurring items, and cashflow dashboard.
- **Phase 2A (Complete):** Debt & Loans (`/debt/`, `/debt/compare/`), Goals & Emergency Fund (`/goals/`), Investments & 3-scenario SIP projections (`/investments/`), and Net Worth dashboard integration.
- **Phase 2B (Complete):** Smart Salary Allocation (`/allocation/`), Forecasting & Retirement (`/forecast/`), Rule-based Insights (`/insights/`), and editable Settings assumptions.
- **Phase 3A (Complete):** Printable Reports (`/reports/`), Security Hardening, Query/Index Optimization, Accessibility & Custom Error Pages, and Tailwind v3.4.17 Production CSS Build.

## 2. Architecture & Isolation Rules
- **Pure-Python Financial Math:** All formulas live exclusively in `planning/calculators/` (`basic.py`, `loans.py`, `growth.py`, `goals.py`, `allocation.py`, `forecast.py`) using `Decimal` (`ROUND_HALF_UP` to 2 decimal places) with zero Django imports.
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

## 5. Phase 2B Salary Allocation Waterfall, Forecasting & Insights
- *Disclaimer: All Phase 2B projections and suggestions are illustrative, based on editable assumptions in Settings, and not financial advice.*
- **Salary Allocation (`/allocation/`):** Strictly ordered waterfall capped by remaining income:
  1. Essential expenses (`essentials`) and 2. Mandatory EMIs (`mandatory_emis`) — if `income < 1 + 2`, stops in deficit mode with shortfall warning and no goal/investment suggestions.
  3. Wants reserve: `min(max(wants_pct% x income, nonessential_recurring), available)` (`wants_pct` default 20%, max 60%).
  4. Emergency minimum: gap to 1 month of essentials spread over 3 months (`gap_min / 3`).
  5. High-interest debt extra: `min(debt_share_pct% x available, qualifying outstanding)` targeting highest rate >= `high_interest_threshold_pct` (default 12%) first.
  6. Emergency full target: remaining gap spread over 6 months (`gap / 6`).
  7. Priority goals (priority `1` first, then larger required monthly) capped at `required_monthly`.
  8. Risk-profile investments (`ALLOCATION_BY_RISK`, gated on emergency saved + step 4/6 >= 1 month essentials), with remainder kept as `unallocated` cash buffer.
- **Forecasting & Retirement (`/forecast/`):** Net worth projection (`project_net_worth`) grows income and expenses annually, compounds current investments + annual surplus at expected return (-2%/base/+2% scenarios), and keeps non-retirement goal savings & loan principal static as a simplification. Retirement calculator (`retirement`) inflates monthly expenses to retirement age and computes corpus needed for a 25-year (default, 5-50) post-retirement drawdown.
- **Insights (`/insights/`):** Deterministic rule engine (`R1`-`R11` in `planning/insights.py`) flagging deficit cashflow, high debt-to-income, overdue items, emergency shortfall, budget overruns, high-interest debt, low/healthy savings rate, idle cash, no investments, and loan interest dominance, with expandable data explanations.

## 6. Phase 3A Reports, Hardening & Known Limitations
- **Printable Reports (`/reports/`):** Monthly and Annual HTML statements formatted for A4 print (`@media print` hides sidebar/controls, enforces readable black-on-white styling, avoids mid-table page breaks, and includes `"Illustrative planning report, not financial advice."`).
- **Hardening:** Environment-only secrets/hosts (`SECRET_KEY` and `ALLOWED_HOSTS` required when `DEBUG=False`), HSTS/SSL/CSP-safe cookie & frame headers (`X-Frame-Options: DENY`, `nosniff`, `same-origin` referrer), env-configurable `ADMIN_URL`, DB-probing `/healthz/` endpoint, and cache-based login throttling (5 failures / 15 min per username+IP).
- **Known Limitations:**
  - *Per-process login throttle:* Default `LocMemCache` throttles per Django worker process; a multi-worker production deployment should back `CACHES` with a shared cache (e.g., Redis).
  - *Live-only Net Worth:* Net worth is computed live from balances, goals, investments, and loan schedules; historical net worth snapshots are not stored, so reports display `"Net Worth as of Today"`.
  - *Illustrative math:* Projections, insights, and reports depend on user-entered assumptions and are not financial advice.

## 7. Admin Module (`administration`)
- **Features:** Single unified Admin panel at `/admin/` (`ADMIN_URL`: overview metrics + 6-month signup chart, user search/filter & activation/admin toggles, `UserFeedback` inbox/triage alongside user `/feedback/` submission, `SystemDefaults` editor, `DefaultCategory` CRUD/toggle, and `AdminActionLog` viewer), active-superuser-only Django DB admin (`DJANGO_ADMIN_URL`, default `dj-admin/`), and idempotent `ensure_admin` CLI.
- **Roles & Access Control:** Normal users receive `404` on all `/admin/` routes and submit/view only their own feedback at `/feedback/`. Admin operators (`is_staff=True`) view aggregate metrics, toggle non-admin users' active status, review feedback, and edit defaults/categories, but receive `404` on admin grant/revoke and `/dj-admin/`. Active superusers (`is_superuser=True`) hold full access; self-demotion/self-deactivation and deactivating the last active superuser are blocked.
- **Privacy Principle:** Admins never access individual user financial records (transactions, budgets, loans, goals, investments, recurring items, allocation plans, or monetary totals). Metrics use SQL aggregate counts only, and personal finance models are excluded from Django DB admin.
- **Audit Log & Semantics:** Every POST-only admin mutation (including feedback triage) wraps an `AdminActionLog` insert inside `transaction.atomic()`. `SystemDefaults` and `DefaultCategory` govern new registrations only and never alter existing users.
- **Limitations:** Active superusers can reset user passwords via `/dj-admin/`; `AdminActionLog` lives in the primary database and is not cryptographically tamper-proof; defaults apply solely to newly registered accounts.

## 8. Engineering Rules (`AGENTS.md`)
- No new dependencies without explicit approval; keep codebase lean and reuse shared templates/components.
- One feature per commit; run `ruff check .` and `python manage.py test` before committing.
