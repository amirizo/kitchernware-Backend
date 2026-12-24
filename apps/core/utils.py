import re
from decimal import Decimal


def format_currency(amount, currency='TZS'):
    """Format amount to Tanzanian Shilling currency format"""
    if amount is None:
        return "TZS 0"

    if isinstance(amount, (int, float, Decimal)):
        formatted = f"{amount:,.0f}" if amount == int(amount) else f"{amount:,.2f}"
        return f"{currency} {formatted}"

    return str(amount)


def calculate_profit_margin(price, cost_price):
    """Calculate profit margin percentage"""
    if cost_price > 0:
        return ((price - cost_price) / cost_price) * 100
    return 0


def tanzanian_mobile(text):
    """"0712 345 678", "+255712345678" or "712345678" as "255712345678". Empty if it isn't one."""
    digits = re.sub(r'\D', '', text)
    if digits.startswith('0'):
        digits = '255' + digits[1:]
    elif len(digits) == 9:
        digits = '255' + digits
    return digits if re.fullmatch(r'255[67]\d{8}', digits) else ''
