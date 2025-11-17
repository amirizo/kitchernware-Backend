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
