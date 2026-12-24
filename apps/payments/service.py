"""
Starting payments and finding out how they ended. What was bought is handed over in one place,
_hand_over, once, and only after Senjaro itself says it was paid. People looking at the payment,
Senjaro's notifications and the check_payments command all lead to refresh().
"""
import logging
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.vendors.subscription import record_payment
from apps.whatsapp import credits

from . import senjaro
from .models import OnlinePayment

logger = logging.getLogger(__name__)

# The page asks every few seconds; Senjaro is asked no more often than this
CHECK_EVERY = timedelta(seconds=3)
# How long a request that got no answer is repeated, and when it is given up
RETRY_FOR, GIVE_UP_AFTER = timedelta(minutes=2), timedelta(minutes=10)
# After this nobody will still pay it
OPEN_FOR = timedelta(days=2)
# A prompt on a phone lasts minutes, but Senjaro can call it pending for days. It is shown as expired
# after this, and still looked up until OPEN_FOR in case it was paid after all
PROMPT_FOR = timedelta(hours=1)
NO_ANSWER = 'NO_ANSWER'
UNCONFIRMED = "We couldn't confirm this payment. If money left your account, contact us before trying again."


def start(payment):
    """Ask Senjaro to begin. Raises senjaro.Refused if it won't."""
    try:
        reference, url = senjaro.create(payment)
    except senjaro.Refused as exc:
        OnlinePayment.objects.filter(pk=payment.pk).update(status=OnlinePayment.FAILED, error=str(exc), request=None)
        raise
    except senjaro.Unclear:
        return  # refresh() tries again
    OnlinePayment.objects.filter(pk=payment.pk).update(reference=reference, checkout_url=url, request=None)
    payment.refresh_from_db()


def undecided():
    """Payments that can still turn out paid: those waiting, and phone prompts that expired lately."""
    return Q(status=OnlinePayment.PENDING) | Q(
        status=OnlinePayment.EXPIRED, method=OnlinePayment.MOBILE, created_at__gt=timezone.now() - OPEN_FOR)


def is_undecided(payment):
    return payment.status == OnlinePayment.PENDING or (
        payment.status == OnlinePayment.EXPIRED and payment.method == OnlinePayment.MOBILE
        and payment.created_at > timezone.now() - OPEN_FOR)


def refresh(payment, now=False):
    """Bring a payment up to date with Senjaro. `now` skips the pause between checks."""
    if payment.status == OnlinePayment.PAID:
        return payment
    time = timezone.now()
    due = OnlinePayment.objects.filter(pk=payment.pk)
    if not now:
        due = due.filter(Q(checked_at=None) | Q(checked_at__lt=time - CHECK_EVERY))
    if not due.update(checked_at=time):
        return payment
    age = time - payment.created_at
    if not payment.reference:
        if payment.status == OnlinePayment.PENDING and age < RETRY_FOR:
            try:
                start(payment)
            except senjaro.Refused:
                pass
        elif payment.status == OnlinePayment.PENDING and age > GIVE_UP_AFTER:
            logger.error('Senjaro never answered about payment %s: check it in their dashboard', payment.pk)
            _close(payment, OnlinePayment.FAILED, NO_ANSWER)
    else:
        open_for = PROMPT_FOR if payment.method == OnlinePayment.MOBILE else OPEN_FOR
        try:
            status = senjaro.status(payment)
        except (senjaro.Refused, senjaro.Unclear):
            # Not known to be unpaid, so not closed early
            status, open_for = OnlinePayment.PENDING, OPEN_FOR
        if status == OnlinePayment.PAID:
            _hand_over(payment)
        elif status != OnlinePayment.PENDING:
            _close(payment, status)
        elif age > open_for:
            _close(payment, OnlinePayment.EXPIRED)
    payment.refresh_from_db()
    return payment


def refresh_open():
    """Everything still undecided, such as when somebody closed the page before paying."""
    waiting = OnlinePayment.objects.filter(undecided())
    return sum(refresh(p, now=True).status == OnlinePayment.PAID for p in waiting)


def _close(payment, status, error=''):
    OnlinePayment.objects.filter(pk=payment.pk, status=OnlinePayment.PENDING).update(status=status, error=error, request=None)


@transaction.atomic
def _hand_over(payment):
    payment = OnlinePayment.objects.select_for_update().select_related('vendor').get(pk=payment.pk)
    if payment.status == OnlinePayment.PAID:
        return
    payment.status, payment.paid_at, payment.error = OnlinePayment.PAID, timezone.now(), ''
    payment.save(update_fields=['status', 'paid_at', 'error'])
    if payment.credits:
        credits.add(payment.vendor, payment.credits, note='Paid online')
    if payment.item != OnlinePayment.WHATSAPP:
        payment.subscription_payment = record_payment(
            payment.vendor, None, period=payment.item, amount=payment.amount - payment.credits_price,
            method=payment.method, reference=payment.reference)
        payment.save(update_fields=['subscription_payment'])
