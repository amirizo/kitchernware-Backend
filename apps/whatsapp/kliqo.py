"""
Kliqo sends our WhatsApp messages, from one number for every shop (its API is described in the
Kliqo project, apps/devapi/messaging/API.md).

Without a key nothing is sent: on a developer's computer messages are printed in the server's
window instead, and the code is always 123456. Anywhere else the feature says it isn't available.
"""
import json
import logging
import uuid
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from django.conf import settings

from .templates import render

logger = logging.getLogger(__name__)

TIMEOUT = 15
PRETEND_CODE = '123456'


class KliqoError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def connected():
    return bool(settings.KLIQO_API_KEY and settings.KLIQO_PHONE_NUMBER_ID)


def pretending():
    return settings.DEBUG and not connected()


def available():
    return connected() or pretending()


def call(method, path, body=None, key=''):
    request = Request(
        settings.KLIQO_URL.rstrip('/') + path, method=method,
        data=None if body is None else json.dumps(body).encode(),
        headers={
            'Authorization': f'Bearer {settings.KLIQO_API_KEY}', 'Content-Type': 'application/json',
            'User-Agent': 'shop-reports/1.0', **({'Idempotency-Key': key} if key else {}),
        })
    try:
        with urlopen(request, timeout=TIMEOUT) as res:
            return json.loads(res.read() or b'{}')
    except HTTPError as exc:
        try:
            code = json.loads(exc.read())['error']['code']
        except Exception:
            code = f'HTTP_{exc.code}'
        raise KliqoError(str(code)[:60]) from exc
    except (OSError, ValueError) as exc:
        logger.warning('Kliqo could not be reached: %s', exc)
        raise KliqoError('UNREACHABLE') from exc


def send_code(phone, language):
    """Send a one-time code to the phone's WhatsApp. Returns the id that check_code needs."""
    if pretending():
        logger.warning('WhatsApp code for %s: %s', phone, PRETEND_CODE)
        return 'pretend'
    if not connected():
        raise KliqoError('NOT_CONNECTED')
    return call('POST', '/otp', {'to': phone, 'channel': 'whatsapp', 'locale': language}, uuid.uuid4().hex)['id']


def check_code(verification_id, code):
    if pretending():
        return code == PRETEND_CODE
    try:
        return bool(call('POST', f'/otp/{verification_id}/check', {'code': code}, uuid.uuid4().hex).get('verified'))
    except KliqoError as exc:
        if exc.code in ('INVALID_CODE', 'INVALID_REQUEST', 'NOT_FOUND', 'MAX_ATTEMPTS_REACHED',
                        'VERIFICATION_EXPIRED', 'VERIFICATION_CLOSED'):
            return False
        raise


def send_report(phone, report, language, values, key):
    """
    Hand one report to Kliqo; returns its id for the message. Asking again with the same `key`
    never sends a second message.
    """
    if pretending():
        logger.warning('WhatsApp to %s:\n%s', phone, render(report, language, values))
        return ''
    if not connected():
        raise KliqoError('NOT_CONNECTED')
    return str(call('POST', '/messages', {
        'phone_number_id': settings.KLIQO_PHONE_NUMBER_ID, 'to': phone, 'type': 'template',
        'template': {
            'name': f'shop_{report}_{language}', 'language': language,
            'components': [{'type': 'body', 'parameters': [{'type': 'text', 'text': v} for v in values]}],
        },
    }, key)['id'])


def message_status(kliqo_id):
    """(status, error code) of a message handed over earlier."""
    found = call('GET', f'/messages/{kliqo_id}')
    return found.get('status'), str((found.get('error') or {}).get('code') or '')[:60]
