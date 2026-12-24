"""
A shop's payments to us as it sees them: those made online, and those a platform admin recorded
for it. Each has a page of its own, so both are put in one shape here.
"""
import re
from bisect import bisect_right
from datetime import date, datetime, time, timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import NotFound

from apps.vendors.models import SubscriptionPayment

from .models import OnlinePayment
from .service import NO_ANSWER, UNCONFIRMED, is_undecided, refresh

# Attempts that weren't paid leave the list after this
SHOW_UNPAID_FOR = timedelta(days=7)
RECORDED = 'r'  # starts the id of a recorded payment; an online one has its uuid


def _covers(period):
    return period and {'starts_on': period.starts_on, 'ends_on': period.ends_on}


def _online(payment):
    # "Subscription, one month, and WhatsApp Go": one line for each
    names = payment.title.split(', and ')
    lines = []
    if payment.item != OnlinePayment.WHATSAPP:
        lines.append({'title': names[0], 'amount': payment.amount - payment.credits_price, 'credits': 0})
    if payment.credits:
        lines.append({'title': names[-1], 'amount': payment.credits_price, 'credits': payment.credits})
    by = payment.started_by
    return {
        'id': str(payment.pk), 'title': payment.title, 'status': payment.status, 'amount': payment.amount,
        'date': payment.paid_at or payment.created_at, 'method': payment.method, 'phone': payment.phone,
        'reference': payment.reference, 'by': (by.get_full_name() or by.email) if by else '',
        'covers': _covers(payment.subscription_payment), 'lines': lines,
        'vat_percent': payment.vat_percent, 'vat': payment.vat,
        'problem': UNCONFIRMED if payment.error == NO_ANSWER else '',
        'checkout_url': payment.checkout_url if payment.status == OnlinePayment.PENDING else '',
    }


def _recorded(payment):
    title = f'Subscription, {payment.get_period_display().lower()}'
    amount = round(payment.amount)
    return {
        'id': f'{RECORDED}{payment.pk}', 'title': title, 'status': OnlinePayment.PAID, 'amount': amount,
        'date': payment.created_at, 'method': payment.method, 'phone': '', 'reference': payment.reference,
        'by': '', 'covers': _covers(payment), 'lines': [{'title': title, 'amount': amount, 'credits': 0}],
        # Not known for these
        'vat_percent': 0, 'vat': 0, 'problem': '', 'checkout_url': '',
    }


def _sources(vendor):
    online = vendor.online_payments.select_related('started_by', 'subscription_payment')
    # An online payment has one of these too: that is the same money. Undone ones were mistakes
    recorded = vendor.subscription_payments.filter(cancelled_at=None, online_payment=None)
    return online.exclude(subscription_payment__cancelled_at__isnull=False), recorded


def all_records(vendor):
    online, recorded = _sources(vendor)
    recent = timezone.now() - SHOW_UNPAID_FOR
    shown = [p for p in online if p.status == OnlinePayment.PAID or p.created_at > recent]
    return sorted([*map(_online, shown), *map(_recorded, recorded)], key=lambda r: r['date'], reverse=True)


def one_record(vendor, key):
    online, recorded = _sources(vendor)
    if re.fullmatch(rf'{RECORDED}\d{{1,9}}', key):
        return _recorded(get_object_or_404(recorded, pk=int(key[1:])))
    try:
        payment = get_object_or_404(online, pk=key)
    except ValidationError:  # not a uuid
        raise NotFound()
    if is_undecided(payment):
        payment = online.get(pk=refresh(payment).pk)
    return _online(payment)

# What platform admins can narrow the list to
STATUS_GROUPS = {
    'paid': [OnlinePayment.PAID],
    'pending': [OnlinePayment.PENDING],
    'unpaid': [OnlinePayment.FAILED, OnlinePayment.CANCELLED, OnlinePayment.EXPIRED],
}


def _everything():
    """
    All shops' payments to us. Unlike what a shop sees, old attempts stay, and so does money paid
    online whose subscription time was undone later.
    """
    # An online payment has one of these too: that is the same money. Undone ones were mistakes
    return OnlinePayment.objects.all(), SubscriptionPayment.objects.filter(cancelled_at=None, online_payment=None)


def _named(search):
    """People whose name or email has every word of it, so "Asha Juma" and "juma asha" both work."""
    people = get_user_model().objects.all()
    for word in search.split():
        people = people.filter(Q(first_name__icontains=word) | Q(last_name__icontains=word) | Q(email__icontains=word))
    return people


def platform_index(status='', search=''):
    """
    Every shop's payments to us, newest first, as (date, kind, pk): enough to sort and page through
    both kinds together. platform_rows() fills in one page of them.
    """
    online, recorded = _everything()
    if status in STATUS_GROUPS:
        online = online.filter(status__in=STATUS_GROUPS[status])
        if status != 'paid':
            recorded = recorded.none()
    if search:
        match = Q(vendor__name__icontains=search) | Q(reference__icontains=search)
        # Phones are kept as 255712345678, but people type 0712 345 678
        digits = re.sub(r'\D', '', search).removeprefix('0')
        by_phone = Q(phone__contains=digits) if len(digits) >= 4 and not re.search(r'[a-z]', search, re.I) else Q()
        # The customer is whoever paid. For one we recorded that isn't known: the shop's administrators
        customers = _named(search)
        online = online.filter(match | by_phone | Q(started_by__in=customers))
        recorded = recorded.filter(match | Q(vendor__in=customers.filter(role='admin').values('vendor')))
    keys = [(paid_at or created_at, 'online', pk) for pk, paid_at, created_at in online.order_by().values_list('pk', 'paid_at', 'created_at')]
    keys += [(created_at, 'recorded', pk) for pk, created_at in recorded.order_by().values_list('pk', 'created_at')]
    return sorted(keys, key=lambda k: (k[0], str(k[2])), reverse=True)


def platform_rows(keys):
    def ids(kind):
        return [pk for _, k, pk in keys if k == kind]

    found = {
        'online': OnlinePayment.objects.select_related('vendor', 'started_by', 'subscription_payment').in_bulk(ids('online')),
        'recorded': SubscriptionPayment.objects.select_related('vendor', 'recorded_by').in_bulk(ids('recorded')),
    }
    return [_platform_row(kind, found[kind][pk]) for _, kind, pk in keys if pk in found[kind]]


def _platform_row(kind, payment):
    row = _online(payment) if kind == 'online' else _recorded(payment)
    if kind == 'recorded' and payment.recorded_by:
        row['by'] = payment.recorded_by.get_full_name() or payment.recorded_by.email
    shown = ('id', 'title', 'status', 'amount', 'date', 'method', 'phone', 'reference', 'by')
    return {
        **{key: row[key] for key in shown},
        'online': kind == 'online',
        'vendor': {'id': payment.vendor_id, 'name': payment.vendor.name},
        # Money may have been taken without us knowing
        'unconfirmed': kind == 'online' and payment.error == NO_ANSWER,
    }


def platform_record(key):
    """One payment in full. One still waiting is looked up with Senjaro first."""
    online, recorded = _everything()
    if re.fullmatch(rf'{RECORDED}\d{{1,9}}', key):
        payment = get_object_or_404(recorded.select_related('vendor', 'recorded_by'), pk=int(key[1:]))
        return {
            **_platform_row('recorded', payment), **_in_full(_recorded(payment)),
            'started_at': payment.created_at, 'checked_at': None, 'undone': False, 'error': '',
        }
    online = online.select_related('vendor', 'started_by', 'subscription_payment')
    try:
        payment = get_object_or_404(online, pk=key)
    except ValidationError:  # not a uuid
        raise NotFound()
    if is_undecided(payment):
        payment = online.get(pk=refresh(payment).pk)
    period = payment.subscription_payment
    return {
        **_platform_row('online', payment), **_in_full(_online(payment)),
        'started_at': payment.created_at, 'checked_at': payment.checked_at,
        'undone': bool(period and period.cancelled_at),
        'error': '' if payment.error == NO_ANSWER else payment.error,
    }


def _in_full(row):
    return {key: row[key] for key in ('covers', 'lines', 'vat_percent', 'vat')}


# The chart's lines. Nobody paid in either of the last two, and neither is a fault
TREND_LINES = {
    OnlinePayment.PAID: 'paid', OnlinePayment.PENDING: 'pending', OnlinePayment.FAILED: 'failed',
    OnlinePayment.CANCELLED: 'cancelled', OnlinePayment.EXPIRED: 'cancelled',
}
DAILY, WEEKLY, MONTHLY = 'daily', 'weekly', 'monthly'


def _periods(reach):
    """How the chart is divided, and the first day of each part up to today."""
    today = timezone.localdate()
    if reach == '12m':
        month = today.year * 12 + today.month - 1
        return MONTHLY, [date(m // 12, m % 12 + 1, 1) for m in range(month - 11, month + 1)]
    if reach == '90d':
        monday = today - timedelta(days=today.weekday())
        return WEEKLY, [monday - timedelta(weeks=w) for w in range(12, -1, -1)]
    return DAILY, [today - timedelta(days=d) for d in range(29, -1, -1)]


def platform_trend(reach):
    """How many payments ended each way over time, on the same dates as the list, and their totals."""
    grain, starts = _periods(reach)
    lines = list(dict.fromkeys(TREND_LINES.values()))
    points = [{'period': day.isoformat(), **dict.fromkeys(lines, 0)} for day in starts]
    totals = {line: {'count': 0, 'amount': 0} for line in lines}
    since = timezone.make_aware(datetime.combine(starts[0], time.min))
    online, recorded = _everything()
    rows = [
        (paid_at or created_at, status, amount) for paid_at, created_at, status, amount in
        online.filter(Q(paid_at__gte=since) | Q(paid_at=None, created_at__gte=since)).order_by()
        .values_list('paid_at', 'created_at', 'status', 'amount')
    ]
    rows += [(at, OnlinePayment.PAID, round(amount)) for at, amount in
             recorded.filter(created_at__gte=since).order_by().values_list('created_at', 'amount')]
    for at, status, amount in rows:
        line = TREND_LINES[status]
        points[bisect_right(starts, timezone.localtime(at).date()) - 1][line] += 1
        totals[line]['count'] += 1
        totals[line]['amount'] += amount
    return {'grain': grain, 'points': points, 'totals': totals}
