"""
Codes sent by email, and what happens around a password: used to reset a forgotten one, and to
sign in when two-factor is on.
"""
import secrets
from datetime import timedelta

from django.db import transaction
from django.db.models import F
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac

from apps.notifications import mail

from .models import EmailCode, User

VALID_FOR = timedelta(minutes=10)
RESEND_AFTER = timedelta(seconds=60)
MAX_ATTEMPTS = 5
# How many codes one person can be sent. Resetting needs no password, so it gets fewer guesses
LIMITS = {
    EmailCode.RESET: (10, timedelta(days=1)),
    EmailCode.SIGN_IN: (10, timedelta(hours=1)),
    EmailCode.TWO_FACTOR: (10, timedelta(hours=1)),
}
WORDS = {
    EmailCode.RESET: ('Your password reset code', 'Reset your password',
                      'Enter this code to choose a new password.',
                      "If you didn't ask for this, ignore this email. Your password stays the same."),
    EmailCode.SIGN_IN: ('Your sign-in code', 'Finish signing in',
                        'Enter this code to sign in.',
                        "If this wasn't you, someone knows your password. Change it as soon as you can."),
    EmailCode.TWO_FACTOR: ('Your confirmation code', 'Turn on two-factor sign-in',
                           'Enter this code to turn on two-factor sign-in.',
                           "If you didn't ask for this, change your password."),
}


class TooManyCodes(Exception):
    pass


def _digest(user, purpose, code):
    return salted_hmac('email-code', f'{user.pk}:{purpose}:{code}', algorithm='sha256').hexdigest()


def _usable(user, purpose):
    return user.email_codes.filter(purpose=purpose, used_at=None, expires_at__gt=timezone.now())


def send_code(user, purpose, wait=True):
    """
    Email the user a new code, which replaces earlier ones. Within a minute of the last one nothing
    is sent: that one still works. With wait=False nobody learns whether it was sent.
    """
    now = timezone.now()
    with transaction.atomic():
        User.objects.select_for_update().get(pk=user.pk)
        if _usable(user, purpose).filter(created_at__gt=now - RESEND_AFTER, attempts__lt=MAX_ATTEMPTS).exists():
            return
        most, period = LIMITS[purpose]
        if user.email_codes.filter(purpose=purpose, created_at__gt=now - period).count() >= most:
            raise TooManyCodes
        # Old codes are only kept for the limits above
        user.email_codes.filter(created_at__lt=now - timedelta(days=2)).delete()
        _usable(user, purpose).update(used_at=now)
        code = f'{secrets.randbelow(10 ** 6):06d}'
        saved = EmailCode.objects.create(
            user=user, purpose=purpose, digest=_digest(user, purpose, code), expires_at=now + VALID_FOR)
    subject, title, text, note = WORDS[purpose]
    parts = {
        'title': title, 'intro': [f'Hi {user.first_name},' if user.first_name else 'Hi,', text], 'code': code,
        'note': f'It works for 10 minutes. Never share it, we will not ask you for it. {note}',
    }
    if not wait:
        mail.send_soon(user.email, subject, **parts)
        return
    try:
        mail.send(user.email, subject, **parts)
    except Exception:
        saved.delete()  # so they can try again at once
        raise


def check_code(user, purpose, typed):
    """The EmailCode if `typed` is right, else None. Each call is one of its few tries."""
    code = _usable(user, purpose).order_by('-created_at').first()
    if not code or not EmailCode.objects.filter(
            pk=code.pk, used_at=None, attempts__lt=MAX_ATTEMPTS).update(attempts=F('attempts') + 1):
        return None
    typed = ''.join(str(typed or '').split())
    return code if constant_time_compare(code.digest, _digest(user, purpose, typed)) else None


def use_code(code):
    """Spend the code. False if someone else just did."""
    return bool(EmailCode.objects.filter(pk=code.pk, used_at=None).update(used_at=timezone.now()))


def notify(user, title, text):
    """Tell someone their account's security changed. Always sent."""
    mail.send_soon(
        user.email, title, title=title,
        intro=[f'Hi {user.first_name},' if user.first_name else 'Hi,', text],
        facts=[('Account', user.email), ('When', timezone.localtime().strftime('%d %B %Y, %H:%M').lstrip('0'))],
        note="If this wasn't you, reset your password now from the sign-in page and tell your shop's administrator.",
        reason='You get this email because it concerns the safety of your account.',
    )


def password_changed(user):
    notify(user, 'Your password was changed', 'The password for your account was just changed.')


def set_new_password(user, password, by_admin=False):
    """
    A forgotten password replaced, by the person or by an administrator. Everyone signed in to the
    account is signed out. An administrator's reset also turns two-factor off, since the person may
    have lost their email too.
    """
    had_two_factor = by_admin and user.two_factor
    user.set_password(password)
    user.sessions_valid_from = timezone.now()
    if by_admin:
        user.two_factor = False
    user.save(update_fields=['password', 'sessions_valid_from', 'two_factor'])
    if by_admin:
        notify(user, 'Your password was changed',
               'An administrator set a new password for your account.'
               + (' Two-factor sign-in was turned off; you can turn it on again in your profile.' if had_two_factor else ''))
    else:
        password_changed(user)


def session_ended(user, token):
    """Whether this token is from before the user's password was reset."""
    since = user.sessions_valid_from
    return bool(since and token.get('iat', 0) < int(since.timestamp()))
