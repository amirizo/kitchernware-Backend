"""
Money in files a shop downloads and uploads.

Everything is stored in TZS. A shop that uses US dollars gets, and sends, files in dollars, at the
rate its screens use. (On screen the app does this itself: see lib/currency.ts there.)
"""
from decimal import Decimal

from .exchange import saved_rate

CENT = Decimal('0.01')


class ShopMoney:
    def __init__(self, vendor):
        saved = saved_rate() if vendor and vendor.currency == 'USD' else None
        # TZS for one unit of the shop's currency
        self.rate = saved.buying if saved else Decimal('1')
        self.code = 'USD' if saved else 'TZS'

    def show(self, tzs):
        """A stored amount in the shop's currency."""
        tzs = Decimal(str(tzs or 0))
        return tzs if self.code == 'TZS' else (tzs / self.rate).quantize(CENT)

    def text(self, tzs):
        """'TZS 45,000.00' or '$16.30'"""
        amount = self.show(tzs)
        if self.code == 'TZS':
            return f'TZS {amount:,.2f}'
        return f"{'-' if amount < 0 else ''}${abs(amount):,.2f}"

    def store(self, amount):
        """An amount from a shop's file as TZS. None stays None."""
        return amount if amount is None else (amount * self.rate).quantize(CENT)
