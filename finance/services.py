from finance.models import Category

DEFAULT_CATEGORIES = [
    ("Salary", Category.Kind.INCOME, False),
    ("Freelance", Category.Kind.INCOME, False),
    ("Other Income", Category.Kind.INCOME, False),
    ("Rent & Housing", Category.Kind.EXPENSE, True),
    ("Food & Groceries", Category.Kind.EXPENSE, True),
    ("Transport", Category.Kind.EXPENSE, True),
    ("Utilities", Category.Kind.EXPENSE, True),
    ("Health", Category.Kind.EXPENSE, True),
    ("Education", Category.Kind.EXPENSE, False),
    ("Subscriptions", Category.Kind.EXPENSE, False),
    ("Shopping", Category.Kind.EXPENSE, False),
    ("Entertainment", Category.Kind.EXPENSE, False),
    ("Other", Category.Kind.EXPENSE, False),
]


def seed_default_categories(user) -> None:
    """Create default income and expense categories for a user (idempotent)."""
    for name, kind, is_essential in DEFAULT_CATEGORIES:
        Category.objects.get_or_create(
            user=user,
            name=name,
            kind=kind,
            defaults={"is_essential": is_essential},
        )
