"""
Shop subscriptions: one plan with everything in it, paid by the month or the year.

A new shop starts on a free trial. When its trial or paid time ends it gets a few extra days, then
becomes view only: its team can still sign in and see everything, but can't change anything until
it is renewed. Shops pay online (apps/payments), or a platform admin records a payment by hand.

The state is worked out from the end date whenever it is needed, so no scheduled job is involved.
"""
import calendar
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from .models import Plan, SubscriptionPayment, Vendor

# Shops ending within this many days count as due for renewal
DUE_SOON_DAYS = 7

# Still allowed in a view-only shop: signing in and out, and people's own account
OPEN_PATHS = (
    '/api/auth/',
    '/api/users/update_profile/',
    '/api/users/change_password/',
    '/api/settings/',
    '/api/notifications/',
    # Paying is how it opens again
    '/api/payments/',
)

ENDED = "Your subscription has ended. You can see everything, but nothing can be changed until it's renewed."


def add_months(day, months):
    """The same day `months` later, or the month's last day if it is shorter."""
    index = day.year * 12 + day.month - 1 + months
    year, month = index // 12, index % 12 + 1
    return day.replace(year=year, month=month, day=min(day.day, calendar.monthrange(year, month)[1]))


def state(vendor, plan=None):
    """
    Where the shop stands today. `status` is one of:
    free (no end date), trial, active (paid), grace (ended, extra days running), ended (view only).
    """
    ends_on = vendor.subscription_ends_on
    if vendor.subscription == Vendor.FREE or ends_on is None:
        return {'status': 'free', 'ends_on': None, 'days_left': None, 'view_only_from': None}
    today = timezone.localdate()
    view_only_from = ends_on + timedelta(days=(plan or Plan.current()).grace_days + 1)
    if today <= ends_on:
        status = 'trial' if vendor.subscription == Vendor.TRIAL else 'active'
    else:
        status = 'grace' if today < view_only_from else 'ended'
    return {
        'status': status,
        # The last day it covers
        'ends_on': ends_on.isoformat(),
        'days_left': max((ends_on - today).days, 0),
        'view_only_from': view_only_from.isoformat(),
    }


def is_view_only(vendor):
    ends_on = vendor.subscription_ends_on
    # Skips the plan lookup for every shop that is not past its end date
    if vendor.subscription == Vendor.FREE or ends_on is None or ends_on >= timezone.localdate():
        return False
    return state(vendor)['status'] == 'ended'


def next_period(vendor, period):
    """First and last day a payment made today would cover. Time left, or used as extra days, counts."""
    today = timezone.localdate()
    start = today
    if state(vendor)['status'] in ('trial', 'active', 'grace'):
        start = vendor.subscription_ends_on + timedelta(days=1)
    months = 12 if period == SubscriptionPayment.YEARLY else 1
    return start, add_months(start, months) - timedelta(days=1)


@transaction.atomic
def record_payment(vendor, by, **details):
    vendor = Vendor.objects.select_for_update().get(pk=vendor.pk)
    starts_on, ends_on = next_period(vendor, details['period'])
    payment = SubscriptionPayment.objects.create(
        vendor=vendor, recorded_by=by, starts_on=starts_on, ends_on=ends_on,
        previous_kind=vendor.subscription, previous_ends_on=vendor.subscription_ends_on, **details,
    )
    vendor.subscription, vendor.subscription_ends_on = Vendor.PAID, ends_on
    vendor.save(update_fields=['subscription', 'subscription_ends_on', 'updated_at'])
    return payment


@transaction.atomic
def cancel_latest_payment(vendor, payment_id):
    """
    Undo a payment recorded by mistake; it stays in the history, marked as cancelled. Only the
    latest can be undone, since later ones build on its dates. Returns None if it isn't the latest.
    """
    vendor = Vendor.objects.select_for_update().get(pk=vendor.pk)
    latest = vendor.subscription_payments.filter(cancelled_at=None).first()
    if latest is None or latest.pk != payment_id:
        return None
    latest.cancelled_at = timezone.now()
    latest.save(update_fields=['cancelled_at'])
    # A date set by hand since then is a decision of its own: leave it
    if vendor.subscription == Vendor.PAID and vendor.subscription_ends_on == latest.ends_on:
        vendor.subscription, vendor.subscription_ends_on = latest.previous_kind, latest.previous_ends_on
        vendor.save(update_fields=['subscription', 'subscription_ends_on', 'updated_at'])
    return latest
