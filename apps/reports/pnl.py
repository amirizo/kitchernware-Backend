"""
Profit & loss statement.

    Gross sales            sum of completed sales' subtotals
  − Discounts
  = Net sales
  − Cost of goods sold     quantity × cost price at the time of sale
  = Gross profit
  − Operating expenses     from the Expenses page, by category
  = Net profit

Tax collected is shown separately: it is owed to the tax authority, not income.
Only completed sales count; pending, cancelled and refunded sales are excluded.
"""
import io
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import DecimalField, ExpressionWrapper, F, Sum, Value
from django.db.models.functions import Coalesce, TruncDate, TruncMonth
from django.utils import timezone

from apps.expenses.models import Expense
from apps.sales.models import Sale, SaleItem

ZERO = Decimal('0')
MONEY = DecimalField(max_digits=14, decimal_places=2)


def _sum(qs, expr):
    return qs.aggregate(v=Coalesce(Sum(expr, output_field=MONEY), Value(ZERO, output_field=MONEY)))['v']


def _cost_expr():
    return ExpressionWrapper(
        F('quantity') * Coalesce(F('unit_cost'), F('product__cost_price')), output_field=MONEY
    )


def _pct(part, whole):
    return round(float(part) / float(whole) * 100, 1) if whole else None


def period_from(params):
    """Defaults to the current month to date."""
    today = timezone.localdate()

    def parse(value):
        try:
            return date.fromisoformat(value) if value else None
        except ValueError:
            return None

    start = parse(params.get('start_date')) or today.replace(day=1)
    end = parse(params.get('end_date')) or today
    if end < start:
        start, end = end, start
    return start, end


def _totals(vendor, start, end):
    sales = Sale.objects.filter(vendor=vendor, status='completed', created_at__date__gte=start, created_at__date__lte=end)
    items = SaleItem.objects.filter(sale__in=sales)
    expenses = Expense.objects.filter(vendor=vendor, date__gte=start, date__lte=end)

    gross_sales = _sum(sales, 'subtotal')
    discounts = _sum(sales, 'discount')
    tax = _sum(sales, 'tax')
    net_sales = gross_sales - discounts
    cogs = _sum(items, _cost_expr())
    gross_profit = net_sales - cogs
    total_expenses = _sum(expenses, 'amount')
    net_profit = gross_profit - total_expenses
    return {
        'sales_count': sales.count(),
        'gross_sales': gross_sales,
        'discounts': discounts,
        'net_sales': net_sales,
        'cogs': cogs,
        'gross_profit': gross_profit,
        'gross_margin': _pct(gross_profit, net_sales),
        'expenses': total_expenses,
        'net_profit': net_profit,
        'net_margin': _pct(net_profit, net_sales),
        'tax_collected': tax,
    }, sales, items, expenses


def totals(vendor, start, end):
    return _totals(vendor, start, end)[0]


def build(vendor, start, end):
    summary, sales, items, expenses = _totals(vendor, start, end)

    # Same-length period immediately before, for comparison
    length = (end - start).days + 1
    prev_end = start - timedelta(days=1)
    prev_start = prev_end - timedelta(days=length - 1)
    previous, *_ = _totals(vendor, prev_start, prev_end)

    labels = dict(Expense.CATEGORY_CHOICES)
    expense_lines = [
        {'category': row['category'], 'label': labels.get(row['category'], row['category']), 'amount': row['total']}
        for row in expenses.values('category').annotate(total=Sum('amount')).order_by('-total')
    ]

    # Trend: by day for ranges up to ~2 months, otherwise by month
    by_month = length > 62
    trunc_sale = TruncMonth('created_at') if by_month else TruncDate('created_at')
    trunc_item = TruncMonth('sale__created_at') if by_month else TruncDate('sale__created_at')
    trunc_exp = TruncMonth('date') if by_month else F('date')

    buckets = {}

    def bucket(key):
        key = key.date() if hasattr(key, 'date') and callable(key.date) else key
        if by_month:
            key = key.replace(day=1)
        return buckets.setdefault(key, {'net_sales': ZERO, 'cogs': ZERO, 'expenses': ZERO})

    for row in sales.annotate(p=trunc_sale).values('p').annotate(
        s=Sum('subtotal'), d=Sum('discount')
    ):
        bucket(row['p'])['net_sales'] += (row['s'] or ZERO) - (row['d'] or ZERO)
    for row in items.annotate(p=trunc_item).values('p').annotate(c=Sum(_cost_expr())):
        bucket(row['p'])['cogs'] += row['c'] or ZERO
    for row in expenses.annotate(p=trunc_exp).values('p').annotate(e=Sum('amount')):
        bucket(row['p'])['expenses'] += row['e'] or ZERO

    trend = []
    for key in sorted(buckets):
        b = buckets[key]
        gross = b['net_sales'] - b['cogs']
        trend.append({
            'period': key.isoformat(),
            'net_sales': b['net_sales'],
            'cogs': b['cogs'],
            'gross_profit': gross,
            'expenses': b['expenses'],
            'net_profit': gross - b['expenses'],
        })

    top_products = [
        {
            'product_id': row['product_id'],
            'name': row['product__name'],
            'quantity': row['qty'],
            'revenue': row['revenue'],
            'cost': row['cost'],
            'gross_profit': row['revenue'] - row['cost'],
            'margin': _pct(row['revenue'] - row['cost'], row['revenue']),
        }
        for row in items.values('product_id', 'product__name').annotate(
            qty=Sum('quantity'), revenue=Sum('total_price'), cost=Sum(_cost_expr())
        ).order_by('-revenue')[:10]
    ]
    top_products.sort(key=lambda r: r['gross_profit'], reverse=True)

    return {
        'period': {'start_date': start.isoformat(), 'end_date': end.isoformat(), 'granularity': 'month' if by_month else 'day'},
        'previous_period': {'start_date': prev_start.isoformat(), 'end_date': prev_end.isoformat()},
        'totals': summary,
        'previous': previous,
        'expenses_by_category': expense_lines,
        'trend': trend,
        'top_products': top_products,
    }


def to_xlsx(report, company, money):
    """The report as a workbook. `money` (ShopMoney) puts the amounts in the shop's currency."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    wb = Workbook()
    ws = wb.active
    ws.title = 'Profit and loss'
    number = '#,##0' if money.code == 'TZS' else '#,##0.00'
    fmt = f'{number};({number});-'

    def amount(tzs):
        return float(money.show(tzs))

    bold = Font(bold=True)
    muted = Font(color='6B7280')
    line = Border(top=Side(style='thin', color='9CA3AF'))
    double = Border(top=Side(style='thin', color='111827'), bottom=Side(style='double', color='111827'))
    head_fill = PatternFill('solid', fgColor='F3F4F6')

    t, p = report['totals'], report['previous']
    period = report['period']
    ws['A1'] = company
    ws['A1'].font = Font(bold=True, size=14)
    ws['A2'] = 'Profit and loss statement'
    ws['A2'].font = Font(bold=True, size=12)
    ws['A3'] = f"{period['start_date']} to {period['end_date']}  ({money.code})"
    ws['A3'].font = muted

    ws.append([])
    ws.append(['', 'This period', 'Previous period'])
    for c in ws[5]:
        c.font = bold
        c.fill = head_fill

    def row(label, cur, prev, style=None, indent=0):
        ws.append([label, amount(cur), amount(prev)])
        r = ws.max_row
        ws.cell(r, 1).alignment = Alignment(indent=indent)
        for col in (2, 3):
            ws.cell(r, col).number_format = fmt
        if style == 'subtotal':
            for col in (1, 2, 3):
                ws.cell(r, col).font = bold
            for col in (2, 3):
                ws.cell(r, col).border = line
        elif style == 'total':
            for col in (1, 2, 3):
                ws.cell(r, col).font = Font(bold=True, size=12)
            for col in (2, 3):
                ws.cell(r, col).border = double

    row('Gross sales', t['gross_sales'], p['gross_sales'])
    row('Less: discounts', -t['discounts'], -p['discounts'], indent=1)
    row('Net sales', t['net_sales'], p['net_sales'], 'subtotal')
    row('Cost of goods sold', -t['cogs'], -p['cogs'], indent=1)
    row('Gross profit', t['gross_profit'], p['gross_profit'], 'subtotal')
    ws.append([])
    ws.append(['Operating expenses'])
    ws.cell(ws.max_row, 1).font = bold
    for e in report['expenses_by_category']:
        row(e['label'], -e['amount'], 0, indent=1)
    if not report['expenses_by_category']:
        ws.append(['No expenses recorded'])
        ws.cell(ws.max_row, 1).font = muted
        ws.cell(ws.max_row, 1).alignment = Alignment(indent=1)
    row('Total expenses', -t['expenses'], -p['expenses'], 'subtotal')
    ws.append([])
    row('Net profit', t['net_profit'], p['net_profit'], 'total')
    ws.append([])
    ws.append(['Gross margin', f"{t['gross_margin']}%" if t['gross_margin'] is not None else '-',
               f"{p['gross_margin']}%" if p['gross_margin'] is not None else '-'])
    ws.append(['Net margin', f"{t['net_margin']}%" if t['net_margin'] is not None else '-',
               f"{p['net_margin']}%" if p['net_margin'] is not None else '-'])
    ws.append(['Completed sales', t['sales_count'], p['sales_count']])
    ws.append(['Tax collected (not income)', amount(t['tax_collected']), amount(p['tax_collected'])])
    ws.cell(ws.max_row, 2).number_format = fmt
    ws.cell(ws.max_row, 3).number_format = fmt
    for r in range(ws.max_row - 3, ws.max_row + 1):
        ws.cell(r, 1).font = muted
    ws.column_dimensions['A'].width = 34
    ws.column_dimensions['B'].width = 18
    ws.column_dimensions['C'].width = 18

    # Trend sheet
    tr = wb.create_sheet('Trend')
    tr.append(['Period', 'Net sales', 'Cost of goods', 'Gross profit', 'Expenses', 'Net profit'])
    for c in tr[1]:
        c.font = bold
        c.fill = head_fill
    for item in report['trend']:
        tr.append([item['period'], amount(item['net_sales']), amount(item['cogs']), amount(item['gross_profit']),
                   amount(item['expenses']), amount(item['net_profit'])])
    for r in tr.iter_rows(min_row=2, min_col=2):
        for c in r:
            c.number_format = fmt
    for col, w in zip('ABCDEF', (14, 16, 16, 16, 16, 16)):
        tr.column_dimensions[col].width = w

    # Products sheet
    pr = wb.create_sheet('Top products')
    pr.append(['Product', 'Qty sold', 'Revenue', 'Cost', 'Gross profit', 'Margin %'])
    for c in pr[1]:
        c.font = bold
        c.fill = head_fill
    for item in report['top_products']:
        pr.append([item['name'], item['quantity'], amount(item['revenue']), amount(item['cost']),
                   amount(item['gross_profit']), item['margin']])
    for r in pr.iter_rows(min_row=2, min_col=3, max_col=5):
        for c in r:
            c.number_format = fmt
    for col, w in zip('ABCDEF', (36, 10, 16, 16, 16, 10)):
        pr.column_dimensions[col].width = w

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
