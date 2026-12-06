# FinPilot Agent & Engineering Rules

- **No new dependencies without asking:** Do not add packages to `requirements.txt` or `requirements-dev.txt` without explicit approval.
- **Keep the codebase lean:** No unused files, functions, templates, or placeholder pages. Remove unused Django boilerplate.
- **Financial math isolation:** All financial formulas live only in `planning/calculators/` as pure Python using `Decimal` (`ROUND_HALF_UP` to 2 decimal places), with no Django imports and full unit test coverage.
- **Ledger & transfer rule:** Transfers are `Transaction` rows with `kind="transfer"` and are never treated as expenses. Never store the same balance twice—derive balances from `opening_balance` plus ledger transactions.
- **Git & verification discipline:** Make one feature per commit and always run `ruff check .` and `python manage.py test` before committing.
- **Reuse templates:** Share base layouts, partial templates, form templates, and UI components across features.
- **Clear communication:** Explain changes in plain English.
