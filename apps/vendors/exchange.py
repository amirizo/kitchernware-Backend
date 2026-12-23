"""
Today's US dollar rate, looked up by itself from free exchange rate APIs that need no key.

ExchangeRate-API comes first and Currency API steps in when it can't be reached. If neither answers,
the last rate stays in use. Looking always happens in the background, so nobody waits for it.

Two figures are kept: the middle rate, to show amounts in dollars, and a lower buying rate, for
dollar cash at the till, since that is nearer to what the shop gets when it changes the notes.
"""
import json
import logging
import threading
from datetime import datetime, timedelta, timezone as tz
from decimal import Decimal
from typing import NamedTuple
from urllib.request import Request, urlopen

from django.conf import settings
from django.db import connection
from django.db.models import Q
from django.utils import timezone

logger = logging.getLogger(__name__)

EAT = tz(timedelta(hours=3))  # Tanzania

# The APIs publish once a day; looking every few hours picks a new rate up soon after
REFRESH_AFTER = timedelta(hours=4)
RETRY_AFTER = timedelta(hours=1)

TIMEOUT = 5
# A jump this big since the last rate is a mistake at the source, not the market
MAX_JUMP = Decimal('0.25')
# The APIs only give the middle rate. The Bank of Tanzania buys dollars at half a percent under it
BUYING_SHARE = Decimal('0.995')

CENT = Decimal('0.01')


class Quote(NamedTuple):
    middle: Decimal
    buying: Decimal
    published: datetime


def _get(url):
    with urlopen(Request(url, headers={'User-Agent': 'exchange-rate-check/1.0'}), timeout=TIMEOUT) as res:
        return res.read().decode('utf-8', 'replace')


def _exchangerate_api():
    data = json.loads(_get('https://open.er-api.com/v6/latest/USD'), parse_float=Decimal)
    middle = Decimal(data['rates']['TZS'])
    return Quote(middle, middle * BUYING_SHARE, datetime.fromtimestamp(data['time_last_update_unix'], tz.utc))


def _currency_api():
    data = json.loads(
        _get('https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@latest/v1/currencies/usd.min.json'),
        parse_float=Decimal)
    middle = Decimal(data['usd']['tzs'])
    return Quote(middle, middle * BUYING_SHARE, datetime.fromisoformat(data['date']).replace(tzinfo=tz.utc))


# In order of preference
SOURCES = {'exchangerate-api': _exchangerate_api, 'currency-api': _currency_api}
MAIN = next(iter(SOURCES))


def _ask(name, last):
    """The source's Quote, or None when it can't be reached or makes no sense."""
    try:
        quote = SOURCES[name]()
        middle, buying = quote.middle.quantize(CENT), quote.buying.quantize(CENT)
        if buying < 1 or (last and abs(middle - last) > last * MAX_JUMP):
            raise ValueError(f'unlikely rate {middle}, the last was {last}')
        return Quote(middle, buying, quote.published)
    except Exception as e:  # whatever went wrong, the answer is the same: do without this source
        logger.warning('Exchange rate from %s failed: %s', name, e)
        return None


def refresh(force=False):
    """Look for a newer rate if one is due. Can take some seconds: not for use while someone waits."""
    from .models import ExchangeRate

    now = timezone.now()
    row, _ = ExchangeRate.objects.get_or_create(currency='USD')
    due = Q() if force else Q(next_check__isnull=True) | Q(next_check__lte=now)
    # Claim the check, so when many people are online only one goes looking
    if not ExchangeRate.objects.filter(due, pk=row.pk).update(next_check=now + RETRY_AFTER):
        return
    name, quote = next(((n, q) for n in SOURCES if (q := _ask(n, row.rate))), (None, None))
    if not quote:
        return
    ExchangeRate.objects.filter(pk=row.pk).update(
        rate=quote.middle, buying=quote.buying, published_at=quote.published, source=name,
        next_check=now + (REFRESH_AFTER if name == MAIN else RETRY_AFTER))


def _refresh_in_background():
    def run():
        try:
            refresh()
        except Exception:
            logger.exception('Exchange rate refresh failed')
        finally:
            connection.close()
    threading.Thread(target=run, name='exchange-rate', daemon=True).start()


def saved_rate():
    """The ExchangeRate last saved, without looking for a newer one. None if there has never been one."""
    from .models import ExchangeRate
    return ExchangeRate.objects.filter(currency='USD', rate__isnull=False, buying__isnull=False).first()


def current_rate():
    """saved_rate(), which also starts a look for a newer one when that's due. Never waits for it."""
    found = saved_rate()
    if settings.EXCHANGE_RATE_LOOKUP and (not found or found.next_check is None or found.next_check <= timezone.now()):
        _refresh_in_background()
    return found
