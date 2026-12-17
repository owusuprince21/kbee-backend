from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from analytics.models import VisitSession


class Command(BaseCommand):
    help = "Delete analytics visits (and their page views) older than N days (default 395, about 13 months)."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=395)

    def handle(self, *args, days, **opts):
        cutoff = timezone.now() - timedelta(days=days)
        deleted, _ = VisitSession.objects.filter(last_seen__lt=cutoff).delete()
        self.stdout.write(self.style.SUCCESS(f"Deleted {deleted} row(s) older than {days} days."))
