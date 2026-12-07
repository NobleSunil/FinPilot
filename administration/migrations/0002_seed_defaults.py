from django.db import migrations

INITIAL_DEFAULT_CATEGORIES = [
    ("Salary", "income", False),
    ("Freelance", "income", False),
    ("Other Income", "income", False),
    ("Rent & Housing", "expense", True),
    ("Food & Groceries", "expense", True),
    ("Transport", "expense", True),
    ("Utilities", "expense", True),
    ("Health", "expense", True),
    ("Education", "expense", False),
    ("Subscriptions", "expense", False),
    ("Shopping", "expense", False),
    ("Entertainment", "expense", False),
    ("Other", "expense", False),
]


def seed_initial_data(apps, schema_editor):
    SystemDefaults = apps.get_model("administration", "SystemDefaults")
    DefaultCategory = apps.get_model("administration", "DefaultCategory")

    SystemDefaults.objects.get_or_create(pk=1)
    for name, kind, is_essential in INITIAL_DEFAULT_CATEGORIES:
        DefaultCategory.objects.get_or_create(
            name=name,
            kind=kind,
            defaults={"is_essential": is_essential, "is_active": True},
        )


def reverse_initial_data(apps, schema_editor):
    SystemDefaults = apps.get_model("administration", "SystemDefaults")
    DefaultCategory = apps.get_model("administration", "DefaultCategory")

    SystemDefaults.objects.filter(pk=1).delete()
    for name, kind, _ in INITIAL_DEFAULT_CATEGORIES:
        DefaultCategory.objects.filter(name=name, kind=kind).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("administration", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(seed_initial_data, reverse_initial_data),
    ]
