import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction


class Command(BaseCommand):
    help = "Create or update an active superuser from ADMIN_USERNAME, ADMIN_EMAIL, ADMIN_PASSWORD."

    @transaction.atomic
    def handle(self, *args, **options):
        username = (os.environ.get("ADMIN_USERNAME") or "").strip()
        email = (os.environ.get("ADMIN_EMAIL") or "").strip()
        password = os.environ.get("ADMIN_PASSWORD") or ""

        if not username or not email or not password:
            raise CommandError(
                "ADMIN_USERNAME, ADMIN_EMAIL, and ADMIN_PASSWORD must all be set."
            )

        user_model = get_user_model()
        user, created = user_model.objects.get_or_create(
            username=username,
            defaults={"email": email},
        )
        user.email = email
        user.is_active = True
        user.is_staff = True
        user.is_superuser = True
        user.set_password(password)
        user.save()

        verb = "created" if created else "updated"
        self.stdout.write(self.style.SUCCESS(f"Admin account '{user.username}' {verb}."))
