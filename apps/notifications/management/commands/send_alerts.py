from django.core.management.base import BaseCommand

from apps.notifications.alerts import send_all


class Command(BaseCommand):
    help = "Email shops about low stock and subscriptions that are ending. Run once a day."

    def handle(self, *args, **options):
        self.stdout.write(', '.join(f'{name}: {n}' for name, n in send_all().items()))
