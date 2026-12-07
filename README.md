# FinPilot (Phase 1, 2A & 2B)

Personal finance web application built with Django 5.2, PostgreSQL, Django Templates, HTMX, Tailwind CSS, and Chart.js.

## Features
- **Phase 1:** Auth (case-insensitive username/email login, password reset), onboarding baseline, transactions ledger with HTMX filtering, category management, monthly budgets, recurring items, and cashflow dashboard.
- **Phase 2A:** Debt & Loan tracking (repayments, amortisation schedule, prepayment simulator, Snowball vs. Avalanche comparison), Goals & Emergency Fund planning (adequacy & what-if calculator), Investments portfolio (category guide & 3-scenario SIP projection chart), and Net Worth dashboard.
- **Phase 2B:** Smart Salary Allocation (`/allocation/`) with 8-step waterfall, plan saving, and plan vs. actuals; Forecasting & Retirement (`/forecast/`) with editable growth/inflation assumptions, 3-scenario net worth projection, retirement corpus & gap analysis, and purchasing-power helper; rule-based Insights (`/insights/`) and dashboard integration. *(Projections and suggestions are illustrative, based on editable assumptions, and not financial advice.)*

## Windows Setup (PowerShell)

1. **Create and activate a virtual environment**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements-dev.txt
   ```

2. **Configure environment variables**
   Copy `.env.example` to `.env` and update values as needed:
   ```powershell
   Copy-Item .env.example .env
   ```
   Default `.env` values:
   - `SECRET_KEY` — any long random string
   - `DEBUG=True`
   - `ALLOWED_HOSTS=localhost,127.0.0.1`
   - `DATABASE_URL=postgres://finpilot:finpilot123@localhost:5432/finpilot`

3. **Create the PostgreSQL role and database**
   ```powershell
   $env:PGPASSWORD="student"
   psql -U postgres -h localhost -c "CREATE USER finpilot WITH PASSWORD 'finpilot123' CREATEDB;"
   psql -U postgres -h localhost -c "CREATE DATABASE finpilot OWNER finpilot;"
   ```

4. **Apply migrations and seed demo data**
   ```powershell
   python manage.py migrate
   python manage.py seed_demo
   ```
   Demo login: `demo` / `demo12345`

5. **Run the development server**
   ```powershell
   python manage.py runserver
   ```
   Open `http://127.0.0.1:8000/`.

6. **Run linting and tests**
   ```powershell
   ruff check .
   python manage.py check
   python manage.py makemigrations --check --dry-run
   python manage.py test
   ```
