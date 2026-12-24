from django.core.management.base import BaseCommand

from apps.payments.service import refresh_open


class Command(BaseCommand):
    help = 'Finish payments nobody is watching any more. Run every 5 minutes.'

    def handle(self, *args, **options):
        self.stdout.write(f'Paid: {refresh_open()}')
