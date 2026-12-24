"""
What the reports say, and sending the ones that are due (`manage.py send_whatsapp_reports`,
run every hour).

A report covers a day, a week (Monday to Sunday) or a calendar month. It goes out on the evening
of the last day it covers, or the next morning.
"""
import logging
from datetime import timedelta

from django.db.models import F, Sum
from django.utils import timezone

from apps.products.models import Product
from apps.reports import pnl
from apps.sales.models import SaleItem
from apps.vendors.money import ShopMoney
from apps.vendors.subscription import is_view_only

from . import credits, kliqo
from .models import DAILY, MONTHLY, OFF, WEEKLY, Message, Recipient

logger = logging.getLogger(__name__)

EVENING_HOUR, MORNING_HOUR = 21, 7
# A morning report that couldn't be sent by now is dropped, not sent in the middle of the day
MORNING_ENDS = 12
MAX_ATTEMPTS = 3
NO_CREDITS = 'NO_CREDITS'
REPORTS = (Message.SALES, Message.BEST_SELLERS, Message.LOW_STOCK)

MONTHS = {
    'en': 'January February March April May June July August September October November December'.split(),
    'sw': 'Januari Februari Machi Aprili Mei Juni Julai Agosti Septemba Oktoba Novemba Desemba'.split(),
}
WORDS = {
    'en': {'to': 'to', 'sold': '{n} sold', 'none': 'none left', 'left': '{n} left', 'more': 'and {n} more'},
    'sw': {'to': 'hadi', 'sold': '{n}', 'none': 'zimeisha', 'left': 'zimebaki {n}', 'more': 'na nyingine {n}'},
}


def period(how_often, last):
    """First day of the period that ends on `last`, or None if none of that length does."""
    if how_often == DAILY:
        return last
    if how_often == WEEKLY and last.weekday() == 6:
        return last - timedelta(days=6)
    if how_often == MONTHLY and (last + timedelta(days=1)).day == 1:
        return last.replace(day=1)
    return None


def period_text(start, end, language):
    months = MONTHS[language]
    last = f'{end.day} {months[end.month - 1]} {end.year}'
    if start == end:
        return last
    first = str(start.day)
    if (start.year, start.month) != (end.year, end.month):
        first += f' {months[start.month - 1]}' + (f' {start.year}' if start.year != end.year else '')
    return f"{first} {WORDS[language]['to']} {last}"


def money(shop_money, tzs):
    amount = shop_money.show(tzs)
    sign = '-' if amount < 0 else ''
    return f'{sign}TSh {abs(amount):,.0f}' if shop_money.code == 'TZS' else f'{sign}${abs(amount):,.2f}'


def _short(text, most=40):
    """One line, as WhatsApp requires of every value."""
    text = ' '.join(str(text).split())
    return text if len(text) <= most else text[:most - 1].rstrip() + '…'


def values(report, vendor, start, end, language):
    """What fills the report's template, or None when there is nothing worth a message."""
    words = WORDS[language]
    head = [_short(vendor.name, 60), period_text(start, end, language)]
    if report == Message.SALES:
        totals = pnl.totals(vendor, start, end)
        cash = ShopMoney(vendor)
        return [*head, money(cash, totals['net_sales']), f"{totals['sales_count']:,}",
                *(money(cash, totals[key]) for key in ('cogs', 'expenses', 'net_profit'))]
    if report == Message.BEST_SELLERS:
        rows = (SaleItem.objects.filter(sale__vendor=vendor, sale__status='completed',
                                        sale__created_at__date__range=(start, end))
                .values('product__name').annotate(n=Sum('quantity')).order_by('-n', 'product__name')[:5])
        found = [f"{i}. {_short(r['product__name'])}, {words['sold'].format(n=r['n'])}" for i, r in enumerate(rows, 1)]
        return [*head, '; '.join(found)] if found else None
    # Stock is as it stands now, so only the day it was looked at is named
    low = Product.objects.filter(vendor=vendor, is_active=True, stock__lte=F('min_stock'))
    count = low.count()
    if not count:
        return None
    names = [f"{_short(p.name)} ({words['left'].format(n=p.stock) if p.stock > 0 else words['none']})"
             for p in low.order_by('stock', 'name')[:8]]
    more = f" {words['more'].format(n=count - 8)}" if count > 8 else ''
    return [head[0], period_text(end, end, language), str(count), ', '.join(names) + more]


def _send(message, start):
    """Send a message row's report. True once Kliqo has it."""
    to = message.recipient
    report = Message.SALES if message.report == Message.TEST else message.report
    content = values(report, to.vendor, start, message.day, to.language)
    if content is None:
        message.delete()
        return False
    if not credits.charge(message):
        # Tried again at the next hour, in case credits are bought meanwhile
        message.status, message.error = Message.FAILED, NO_CREDITS
        message.save(update_fields=['status', 'error'])
        return False
    message.attempts += 1
    try:
        message.kliqo_id = kliqo.send_report(to.phone, report, to.language, content, f'shop-report-{message.pk}')
        message.status, message.error = Message.ACCEPTED, ''
    except kliqo.KliqoError as exc:
        # An earlier try did arrive, but its answer was lost and the figures have moved since
        message.status = Message.ACCEPTED if exc.code == 'IDEMPOTENCY_KEY_REUSED' else Message.FAILED
        message.error = '' if message.status == Message.ACCEPTED else exc.code
    message.save(update_fields=['attempts', 'kliqo_id', 'status', 'error'])
    if message.status == Message.FAILED:
        credits.refund(message)
    return message.status == Message.ACCEPTED


def send_test(recipient):
    """Today's sales so far, now."""
    today = timezone.localdate()
    message = Message.objects.create(recipient=recipient, report=Message.TEST, day=today)
    _send(message, today)
    return message


def due(now):
    """(when, last day covered) of the reports to send at this hour, or None."""
    if now.hour >= EVENING_HOUR:
        return Recipient.EVENING, now.date()
    if MORNING_HOUR <= now.hour < MORNING_ENDS:
        return Recipient.MORNING, now.date() - timedelta(days=1)
    return None


def send_due(now=None):
    """Send what is due and wasn't sent yet. Safe to run as often as you like."""
    when = due(timezone.localtime(now))
    if when is None:
        return 0
    send_at, last = when
    sent = 0
    recipients = Recipient.objects.filter(
        verified_at__isnull=False, send_at=send_at, vendor__is_active=True, vendor__whatsapp_credits__gt=0,
    ).select_related('vendor')
    for recipient in recipients:
        try:
            if is_view_only(recipient.vendor):
                continue
            for report in REPORTS:
                how_often = getattr(recipient, report)
                start = None if how_often == OFF else period(how_often, last)
                if start is None:
                    continue
                message, _ = Message.objects.get_or_create(recipient=recipient, report=report, day=last)
                if message.status in (Message.SENDING, Message.FAILED) and message.attempts < MAX_ATTEMPTS \
                        and not message.kliqo_id:
                    sent += _send(message, start)
        except Exception:
            logger.exception('WhatsApp reports for recipient %s failed', recipient.pk)  # the others still get theirs
    return sent


def update_statuses():
    """Ask what became of recent messages, so a shop can see when a phone isn't reached."""
    if not kliqo.connected():
        return
    since = timezone.now() - timedelta(days=2)
    waiting = Message.objects.filter(status=Message.ACCEPTED, created_at__gte=since).exclude(kliqo_id='')
    for message in waiting:
        try:
            status, error = kliqo.message_status(message.kliqo_id)
        except kliqo.KliqoError as exc:
            logger.warning('Kliqo gave no message status: %s', exc.code)
            return
        if status in ('delivered', 'read'):
            message.status = Message.DELIVERED
        elif status == 'failed':
            message.status, message.error = Message.FAILED, error
        else:
            continue
        message.save(update_fields=['status', 'error'])
        if status == 'failed':
            credits.refund(message)
