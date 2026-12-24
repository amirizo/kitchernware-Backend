"""
Senjaro Pay takes the money: mobile money by a prompt on the phone, cards on its own page
(https://docs.senjaropay.com).

Without keys nothing is charged: on a developer's computer payments are pretended and count as paid
after a few seconds. Anywhere else online payment says it isn't available.
"""
import json
import logging
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)

TIMEOUT = 20
PRETEND = 'PRETEND-'
CREATE = {'mobile': 'payments/create', 'card': 'card/pay'}
# Their word: ours. The live system doesn't keep to the words in its documentation (mobile money says
# SUCCESS, not COMPLETED), so all of them count for both. Any other word counts as still waiting
STATUS = {
    'pending': 'pending', 'processing': 'pending',
    'completed': 'paid', 'success': 'paid',
    'failed': 'failed', 'fail': 'failed',
    'cancelled': 'cancelled', 'canceled': 'cancelled', 'expired': 'expired',
}


class Refused(Exception):
    """Senjaro said no, so nothing was started."""


class Unclear(Exception):
    """No clear answer: it may or may not have been done."""


def connected():
    return bool(settings.SENJARO_PUBLIC_KEY and settings.SENJARO_SECRET_KEY)


def pretending():
    return settings.DEBUG and not connected()


def available():
    return connected() or pretending()


def call(path, body, key=''):
    request = Request(
        f'{settings.SENJARO_URL.rstrip("/")}/senjaropay/merchant/{path}', method='POST', data=json.dumps(body).encode(),
        headers={
            'Content-Type': 'application/json', 'User-Agent': 'shop-payments/1.0',
            'x-api-key': settings.SENJARO_PUBLIC_KEY, 'x-api-secret': settings.SENJARO_SECRET_KEY,
            **({'x-idempotency-key': key} if key else {}),
        })
    try:
        with urlopen(request, timeout=TIMEOUT) as res:
            found = json.loads(res.read())
    except HTTPError as exc:
        try:
            message = str(json.loads(exc.read())['message'])
        except Exception:
            message = ''
        logger.warning('Senjaro answered %s to %s: %s', exc.code, path, message)
        raise (Refused if 400 <= exc.code < 500 and exc.code != 408 else Unclear)(f'{exc.code} {message}'[:200]) from exc
    except (OSError, ValueError) as exc:
        logger.warning('Senjaro could not be reached: %s', exc)
        raise Unclear('No answer') from exc
    if not isinstance(found, dict):
        raise Unclear('Unexpected answer')
    return found


def create(payment):
    """Start it. Returns (reference, page to pay on). Safe to repeat: the payment's id is the key."""
    if pretending():
        logger.warning('Pretending %s pays TZS %s', payment.phone, payment.amount)
        return f'{PRETEND}{payment.id}', f'{settings.SITE_URL}/payment/' if payment.method == 'card' else ''
    data = call(CREATE[payment.method], payment.request, str(payment.id)).get('data')
    if not isinstance(data, dict) or not data.get('reference'):
        raise Unclear('No reference in the answer')
    url = str(data.get('checkout_url') or '')
    if payment.method == 'card' and not url.startswith('https://'):
        raise Unclear('No page to pay on in the answer')
    return str(data['reference']), url


def status(payment):
    """Where it stands, in our words. Paid only if it is this payment and the full amount."""
    if payment.reference.startswith(PRETEND):
        return 'paid' if pretending() and timezone.now() - payment.created_at > timedelta(seconds=6) else 'pending'
    if payment.method == 'card':
        # Only the inner part: the outer "status" is "success" for every answer
        data = call('card/status', {'reference': payment.reference}).get('data')
    else:
        found = call('payments/status', {'referenceId': payment.reference})
        data = found['data'] if isinstance(found.get('data'), dict) else found
    if not isinstance(data, dict):
        raise Unclear('Unexpected answer')
    word = str(data.get('status', '')).lower()
    ours = STATUS.get(word)
    if ours is None:
        logger.error('Senjaro: unknown status "%s" for %s', word, payment.reference)
        return 'pending'
    if ours == 'paid' and not _matches(payment, data):
        logger.error('Senjaro says %s is paid, but its details differ from ours: look into it', payment.reference)
        return 'pending'
    return ours


def _matches(payment, data):
    amount, currency = data.get('amount'), data.get('currency')
    if isinstance(amount, dict):
        amount, currency = amount.get('value'), amount.get('currency')
    try:
        enough = Decimal(str(amount)) >= payment.amount
    except InvalidOperation:
        return False
    return enough and currency == 'TZS' and str(data.get('reference') or data.get('reference_id')) == payment.reference
