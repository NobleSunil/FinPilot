"""Static illustrative reference metadata for Phase 2A investment categories.

All expected return percentages are illustrative editable assumptions only,
never guaranteed returns, and do not constitute financial advice.
"""

from decimal import Decimal

EXPECTED_RETURNS: dict[str, Decimal] = {
    "FD": Decimal("7.00"),
    "RD": Decimal("6.50"),
    "MF": Decimal("12.00"),
    "INDEX": Decimal("11.00"),
    "PPF": Decimal("7.10"),
    "GSEC": Decimal("7.00"),
    "NPS": Decimal("10.00"),
}

ALLOCATION_BY_RISK: dict[str, dict[str, int]] = {
    "conservative": {"FD": 30, "RD": 20, "PPF": 30, "GSEC": 20},
    "moderate": {"FD": 15, "PPF": 20, "INDEX": 35, "MF": 20, "NPS": 10},
    "aggressive": {"INDEX": 40, "MF": 35, "NPS": 10, "PPF": 10, "FD": 5},
}

INVESTMENT_GUIDE: dict[str, dict[str, str]] = {
    "FD": {
        "label": "Fixed Deposit (FD)",
        "description": "Fixed-tenure bank deposit with predetermined interest rate.",
        "risk": "Low",
        "liquidity": "Moderate (premature penalty may apply)",
        "horizon": "1–5 years",
    },
    "RD": {
        "label": "Recurring Deposit (RD)",
        "description": "Monthly fixed deposit suited for disciplined short-term saving.",
        "risk": "Low",
        "liquidity": "Moderate",
        "horizon": "1–5 years",
    },
    "MF": {
        "label": "Mutual Funds (MF)",
        "description": "Actively managed equity or hybrid funds subject to market risk.",
        "risk": "High",
        "liquidity": "High (exit load may apply short term)",
        "horizon": "5+ years",
    },
    "INDEX": {
        "label": "Index Funds",
        "description": "Low-cost passive funds tracking broad market indices.",
        "risk": "High",
        "liquidity": "High",
        "horizon": "5+ years",
    },
    "PPF": {
        "label": "Public Provident Fund (PPF)",
        "description": "Government-backed long-term tax-advantaged savings scheme.",
        "risk": "Very Low",
        "liquidity": "Low (15-year lock-in with partial withdrawal rules)",
        "horizon": "15 years",
    },
    "GSEC": {
        "label": "Government Securities (G-Sec)",
        "description": "Sovereign debt instruments issued by the Government of India.",
        "risk": "Low",
        "liquidity": "Moderate",
        "horizon": "3–10 years",
    },
    "NPS": {
        "label": "National Pension System (NPS)",
        "description": "Market-linked retirement savings blending equity and debt.",
        "risk": "Moderate–High",
        "liquidity": "Low (retirement lock-in)",
        "horizon": "10+ years",
    },
}
