"""
Shops pay for WhatsApp reports with credits, at Kliqo's own prices: the packs it sells and what one
message uses. Both are read from its public price list, so nothing is set here.

All shops send from one number, so Kliqo knows one account; each shop's share of it is kept here.
Shops buy packs online (apps/payments), which calls add() once the money is in.
"""
import json
import logging
from decimal import Decimal
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.db.models import F

from apps.notifications import mail
from apps.vendors.models import Vendor

from .models import Credit, Message

logger = logging.getLogger(__name__)

FRESH_FOR, RETRY_AFTER = 60 * 60, 60
# What a report uses if Kliqo's list was never read
USUAL_COST = 5
# Administrators get one email when the balance falls below this
LOW = 50


def _read():
    with urlopen(Request(settings.KLIQO_PRICES_URL, headers={'User-Agent': 'shop-reports/1.0'}), timeout=5) as res:
        data = json.loads(res.read())
    packs = [
        {'code': str(p['code']), 'name': str(p['name']), 'price': str(Decimal(p['price'])), 'credits': int(p['credits'])}
        for p in data['credit_packs'] if p['category'] == 'whatsapp' and data['currency'] == 'TZS'
    ]
    cost = int(data['whatsapp_credits']['utility'])
    if not packs or cost < 1:
        raise ValueError('no WhatsApp prices in the list')
    return {'packs': sorted(packs, key=lambda p: p['credits']), 'cost': cost}


def prices():
    """{'packs': [...], 'cost': credits a report uses}. The last list read stays in use if Kliqo can't be reached."""
    if not cache.get('kliqo-prices-fresh'):
        try:
            cache.set('kliqo-prices', _read(), None)
            cache.set('kliqo-prices-fresh', True, FRESH_FOR)
        except Exception as exc:
            logger.warning('Kliqo prices could not be read: %s', exc)
            cache.set('kliqo-prices-fresh', True, RETRY_AFTER)
    return cache.get('kliqo-prices') or {'packs': [], 'cost': USUAL_COST}


@transaction.atomic
def add(vendor, credits, note='', by=None):
    """Add credits to a shop, or take some back with a negative number. False if it has too few."""
    vendor = Vendor.objects.select_for_update().get(pk=vendor.pk)
    balance = vendor.whatsapp_credits + credits
    if balance < 0:
        return False
    Vendor.objects.filter(pk=vendor.pk).update(whatsapp_credits=balance)
    Credit.objects.create(vendor=vendor, credits=credits, note=note, added_by=by)
    return True


@transaction.atomic
def charge(message):
    """Take a message's price from its shop, once. False if the shop has too few credits."""
    message = Message.objects.select_for_update().select_related('recipient__vendor').get(pk=message.pk)
    if message.cost:
        return True  # paid on an earlier try
    vendor, cost = message.recipient.vendor, prices()['cost']
    if not Vendor.objects.filter(pk=vendor.pk, whatsapp_credits__gte=cost).update(whatsapp_credits=F('whatsapp_credits') - cost):
        return False
    Message.objects.filter(pk=message.pk).update(cost=cost)
    vendor.refresh_from_db(fields=['whatsapp_credits'])
    if vendor.whatsapp_credits < LOW <= vendor.whatsapp_credits + cost:
        transaction.on_commit(lambda: _warn(vendor))
    return True


@transaction.atomic
def refund(message):
    """Give back what a message that didn't arrive cost, once."""
    cost = Message.objects.select_for_update().get(pk=message.pk).cost
    if cost:
        Message.objects.filter(pk=message.pk).update(cost=0)
        Vendor.objects.filter(pk=message.recipient.vendor_id).update(whatsapp_credits=F('whatsapp_credits') + cost)


def _warn(vendor):
    for email in vendor.members.filter(role='admin', is_active=True).values_list('email', flat=True):
        mail.send_soon(
            email, 'Your WhatsApp credits are running low', shop=vendor.name, title='WhatsApp credits are running low',
            intro=[f'Your shop has {vendor.whatsapp_credits} credits left. When they run out, reports on WhatsApp stop until you buy more.'],
            button=('See your credits', '/?page=whatsapp'))
