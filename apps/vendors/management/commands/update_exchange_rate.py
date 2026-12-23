from django.core.management.base import BaseCommand

from apps.vendors.exchange import EAT, refresh, saved_rate


class Command(BaseCommand):
    help = "Look up today's US dollar rate if it's due. Run it every hour, e.g. from cron."

    def add_arguments(self, parser):
        parser.add_argument('--force', action='store_true', help='Look now, even if the last rate is recent')

    def handle(self, *args, force=False, **options):
        refresh(force=force)
        found = saved_rate()
        if not found:
            self.stderr.write('No rate yet: none of the sources answered.')
            return
        self.stdout.write(
            f'1 USD = TZS {found.rate}, buying {found.buying} ({found.source}, {found.published_at.astimezone(EAT):%Y-%m-%d})')
