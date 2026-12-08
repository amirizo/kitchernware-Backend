import getpass

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

from apps.vendors.serializers import unique_username

User = get_user_model()


class Command(BaseCommand):
    help = 'Create a platform administrator: manages shops (vendors) and has no shop of its own.'

    def add_arguments(self, parser):
        parser.add_argument('--email', required=True)
        parser.add_argument('--first-name', default='Platform')
        parser.add_argument('--last-name', default='Admin')
        parser.add_argument('--password', help='Prompted for when omitted')

    def handle(self, *args, **opts):
        email = opts['email'].lower()
        if User.objects.filter(email__iexact=email).exists():
            raise CommandError(f'An account with {email} already exists.')
        password = opts['password'] or getpass.getpass('Password: ')
        try:
            validate_password(password)
        except ValidationError as exc:
            raise CommandError(' '.join(exc.messages))
        user = User(
            email=email,
            username=unique_username(email),
            first_name=opts['first_name'],
            last_name=opts['last_name'],
            role='superadmin',
            vendor=None,
            is_staff=True,
            is_superuser=True,
        )
        user.set_password(password)
        user.save()
        self.stdout.write(self.style.SUCCESS(f'Platform administrator {email} created.'))
