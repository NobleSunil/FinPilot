# FinPilot (Phase 1, 2A, 2B & 3A)

Personal finance web application built with Django 5.2, PostgreSQL, Django Templates, HTMX, Tailwind CSS (standalone v3.4.17 build), and Chart.js.

## Features
- **Phase 1:** Auth (case-insensitive username/email login, password reset), onboarding baseline, transactions ledger with HTMX filtering, category management, monthly budgets, recurring items, and cashflow dashboard.
- **Phase 2A:** Debt & Loan tracking (repayments, amortisation schedule, prepayment simulator, Snowball vs. Avalanche comparison), Goals & Emergency Fund planning (adequacy & what-if calculator), Investments portfolio (category guide & 3-scenario SIP projection chart), and Net Worth dashboard.
- **Phase 2B:** Smart Salary Allocation (`/allocation/`) with 8-step waterfall, plan saving, and plan vs. actuals; Forecasting & Retirement (`/forecast/`) with editable assumptions, 3-scenario net worth projection, retirement corpus & gap analysis, and purchasing-power helper; rule-based Insights (`/insights/`). *(Projections and suggestions are illustrative, based on editable assumptions, and not financial advice.)*
- **Phase 3A:** Printable Monthly & Annual Reports (`/reports/`) with A4 `@media print` styling, environment-driven security hardening, cache-backed login throttling, `/healthz/` readiness probe, custom 403/404/500 error pages, N+1 query batching, accessibility polish, and a minified Tailwind CSS production build.

## Windows Setup (PowerShell)

1. **Create and activate a virtual environment**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements-dev.txt
   ```

2. **Configure environment variables**
   ```powershell
   Copy-Item .env.example .env
   ```
   | Variable | Default / Example | Purpose |
   | --- | --- | --- |
   | `SECRET_KEY` | *(required)* | Django cryptographic signing key; fails on startup if missing |
   | `DEBUG` | `False` (`True` in local `.env`) | Enables debug mode only when `True` |
   | `ALLOWED_HOSTS` | *(required if `DEBUG=False`)* | Comma-separated hostnames |
   | `CSRF_TRUSTED_ORIGINS` | `""` | Comma-separated trusted HTTPS origins |
   | `DATABASE_URL` | `postgres://finpilot:finpilot123@localhost:5432/finpilot` | PostgreSQL connection URL |
   | `ADMIN_URL` | `admin/` | Customizable Django admin URL prefix |
   | `SECURE_HSTS_SECONDS` | `31536000` | HSTS max-age when `DEBUG=False` |
   | `SECURE_HSTS_INCLUDE_SUBDOMAINS` | `True` | HSTS subdomain flag when `DEBUG=False` |
   | `SECURE_HSTS_PRELOAD` | `False` | HSTS preload flag when `DEBUG=False` |
   | `SECURE_SSL_REDIRECT` | `True` | Force HTTPS redirects when `DEBUG=False` |
   | `TRUST_PROXY_SSL_HEADER` | `False` | Honor `X-Forwarded-Proto: https` behind a reverse proxy |
   | `LOG_LEVEL` | `INFO` | Console logging threshold |
   | `EMAIL_BACKEND` | `django.core.mail.backends.console.EmailBackend` | Email backend |
   | `DEFAULT_FROM_EMAIL` | `FinPilot <noreply@finpilot.local>` | Default sender address |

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

5. **Run the development server & CSS build scripts**
   ```powershell
   python manage.py runserver
   ```
   Open `http://127.0.0.1:8000/`.
   - Build minified production CSS once (`tools/tailwindcss.exe` v3.4.17 required, gitignored): `.\scripts\build_css.ps1`
   - Watch templates/JS during frontend edits: `.\scripts\watch_css.ps1`

6. **Lint, test, and deployment checks**
   ```powershell
   ruff check .
   python manage.py check
   python manage.py check --deploy
   python manage.py makemigrations --check --dry-run
   python manage.py test
   ```
