"""
Emails to a shop's administrators, sent once a day by `manage.py send_alerts`:
low stock (only when something new ran low) and a subscription that is about to end or has ended.
"""
import logging
from datetime import date, timedelta

from django.db.models import F

from apps.products.models import Product
from apps.vendors.models import Plan, Vendor
from apps.vendors.subscription import state

from . import mail

logger = logging.getLogger(__name__)

MOST_ROWS = 20


def _send_to_admins(vendor, subject, **parts):
    """True if at least one administrator got it."""
    sent = False
    for email in vendor.members.filter(role='admin', is_active=True).values_list('email', flat=True):
        try:
            mail.send(email, subject, shop=vendor.name, **parts)
            sent = True
        except Exception:
            logger.exception('Alert for shop %s was not sent', vendor.pk)
    return sent


def low_stock(vendor):
    products = list(Product.objects.filter(vendor=vendor, is_active=True, stock__lte=F('min_stock')).order_by('stock', 'name'))
    ids = [p.pk for p in products]
    if set(ids) - set(vendor.low_stock_sent):
        out = sum(p.stock <= 0 for p in products)
        count = len(products)
        title = f'{count} {"product is" if count == 1 else "products are"} running low'
        if not _send_to_admins(
            vendor, f'{vendor.name}: {title}', title=title,
            intro=['Time to restock.' + (f' {out} of them {"has" if out == 1 else "have"} run out.' if out else '')
                   if count > 1 else 'Time to restock.'],
            table={'head': ['Product', 'In stock', 'Alert at'],
                   'rows': [[p.name, 'Out of stock' if p.stock <= 0 else str(p.stock), str(p.min_stock)]
                            for p in products[:MOST_ROWS]]},
            more=f'And {count - MOST_ROWS} more.' if count > MOST_ROWS else '',
            button=('Open inventory', '/?page=inventory'),
            reason='You can turn off low stock emails in Settings.',
        ):
            return False
        sent = True
    else:
        sent = False
    # What recovers leaves the list, so it is reported again if it runs low again
    if ids != vendor.low_stock_sent:
        Vendor.objects.filter(pk=vendor.pk).update(low_stock_sent=ids)
    return sent


def _day(value):
    return value.strftime('%d %B %Y').lstrip('0')


def subscription(vendor, plan):
    now = state(vendor, plan)
    status, left = now['status'], now['days_left']
    if status == 'free' or (status in ('trial', 'active') and left > 7):
        return False
    stage = status if status in ('grace', 'ended') else 'last' if left <= 1 else 'week'
    key = f"{now['ends_on']}:{stage}"
    if vendor.subscription_alert_sent == key:
        return False
    ends_on, view_only = date.fromisoformat(now['ends_on']), date.fromisoformat(now['view_only_from'])
    what = 'free trial' if vendor.subscription == Vendor.TRIAL else 'subscription'
    after = 'After that you can still sign in and see everything, but you can\'t sell or change anything until you renew.'
    if stage == 'ended':
        title, text = 'Your shop is now view only', (
            f"Your {what} ended on {_day(ends_on)}. You can still see everything, but you can't sell or change anything "
            'until you renew. Nothing has been deleted.')
    elif stage == 'grace':
        title, text = f'Your {what} has ended', f'Your shop keeps working until {_day(view_only - timedelta(days=1))}. {after}'
    else:
        when = {0: 'today', 1: 'tomorrow'}.get(left, f'in {left} days')
        title, text = f'Your {what} ends {when}', f'It covers your shop until {_day(ends_on)}. Renew to keep selling without a break.'
    if not _send_to_admins(
        vendor, title, title=title, intro=[text],
        button=('See your subscription', '/?page=subscription'),
        reason='You can turn off subscription emails in Settings.',
    ):
        return False
    Vendor.objects.filter(pk=vendor.pk).update(subscription_alert_sent=key)
    return True


def send_all():
    plan = Plan.current()
    counts = {'low stock': 0, 'subscription': 0}
    for vendor in Vendor.objects.filter(is_active=True):
        try:
            if vendor.alert_subscription:
                counts['subscription'] += subscription(vendor, plan)
            if vendor.alert_low_stock and state(vendor, plan)['status'] != 'ended':
                counts['low stock'] += low_stock(vendor)
        except Exception:
            logger.exception('Alerts for shop %s failed', vendor.pk)  # the other shops still get theirs
    return counts
