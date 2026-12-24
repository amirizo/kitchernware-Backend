"""
Every email the system sends, in one design (templates/emails/message.html and .txt).

An email is described by its parts, all optional but the title:
    title, intro (paragraphs), code, facts [(label, value)], table {head, rows}, more (line under
    the table), button (label, path on the website), note (small print), reason (why they got it)
"""
import logging
import re
import threading

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db import connection
from django.template.loader import render_to_string

logger = logging.getLogger(__name__)


def send(to, subject, **parts):
    """Send one email now. Raises if the mail server refuses it or can't be reached."""
    if parts.get('button'):
        label, path = parts['button']
        parts['button'] = {'label': label, 'url': settings.SITE_URL.rstrip('/') + path}
    context = {'subject': subject, 'sender': settings.EMAIL_FROM_NAME, **parts}
    message = EmailMultiAlternatives(
        # A shop's name can be in the subject: keep it to one line
        subject=' '.join(subject.split()),
        body=re.sub(r'\n{3,}', '\n\n', render_to_string('emails/message.txt', context)).strip() + '\n',
        to=[to],
        # Asks out-of-office replies not to answer
        headers={'Auto-Submitted': 'auto-generated'},
    )
    message.attach_alternative(render_to_string('emails/message.html', context), 'text/html')
    message.send()


def send_soon(to, subject, **parts):
    """Send without making anyone wait. A failure is logged, never shown."""
    def run():
        try:
            send(to, subject, **parts)
        except Exception:
            logger.exception('Email "%s" was not sent', subject)
        finally:
            if settings.EMAIL_IN_BACKGROUND:
                connection.close()
    if settings.EMAIL_IN_BACKGROUND:
        threading.Thread(target=run, name='email', daemon=True).start()
    else:
        run()
