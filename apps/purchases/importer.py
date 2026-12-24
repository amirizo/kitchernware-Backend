"""
Filling a new purchase from a spreadsheet.

The template lists the shop's products (narrowed by supplier, category or low stock) with each
one's SKU already filled in. The person types how many came in and uploads it; every row with a
quantity becomes a line on the purchase form. Nothing is saved here: the form is saved as usual.

Columns (header names are matched loosely, in any order):
    SKU | Product | Category | Unit | Quantity | Unit cost

- SKU (or barcode) picks the product exactly. A row without one is matched by product name,
  and only when exactly one of the shop's products has that name.
- Rows with no quantity are rows that didn't come in: they are skipped without a word.
- Unit costs are in the shop's currency (Settings); the app stores them in TZS.
- An empty unit cost means the product's current cost price.
"""
import io

from django.db.models import F, Q

from apps.products.importer import ImportFileError, _decimal, _norm_header, _read_rows
from apps.products.models import Product
from apps.vendors.money import ShopMoney

MAX_ROWS = 5000
# Products listed by name when a row matches more than one
MAX_CANDIDATES = 10

HEADER_ALIASES = {
    'sku': 'sku', 'code': 'sku', 'productcode': 'sku', 'itemcode': 'sku',
    'barcode': 'sku', 'ean': 'sku',
    'product': 'name', 'productname': 'name', 'name': 'name', 'item': 'name', 'itemname': 'name',
    'description': 'name', 'productdescription': 'name',
    'quantity': 'quantity', 'qty': 'quantity', 'quantityreceived': 'quantity', 'received': 'quantity',
    'unitcost': 'unit_cost', 'cost': 'unit_cost', 'costprice': 'unit_cost', 'price': 'unit_cost',
    'buyingprice': 'unit_cost', 'purchaseprice': 'unit_cost', 'unitprice': 'unit_cost',
}

TEMPLATE_HEADER = ['SKU', 'Product', 'Category', 'Unit', 'Quantity', 'Unit cost']


def _any_of(field, choice):
    """Products whose field is one of the chosen ids, or empty when NONE is chosen."""
    ids, none = choice
    q = Q(**{f'{field}_id__in': ids}) if ids else Q(pk__in=[])
    if none:
        q |= Q(**{f'{field}__isnull': True})
    return q


NONE = 'none'


def template_products(vendor, suppliers=None, categories=None, low_stock=False):
    """
    The active products a template lists, grouped by category and then by name.
    suppliers / categories: (ids, include_none) or None for "any". A product is listed when it
    matches one of the chosen suppliers and one of the chosen categories.
    """
    qs = Product.objects.filter(vendor=vendor, is_active=True).select_related('category')
    if suppliers:
        qs = qs.filter(_any_of('supplier', suppliers))
    if categories:
        qs = qs.filter(_any_of('category', categories))
    if low_stock:
        qs = qs.filter(stock__lte=F('min_stock'))
    return qs.order_by(F('category__name').asc(nulls_last=True), 'name', 'id')


def build_template(products, money):
    """The template workbook as bytes. `money` (ShopMoney) puts costs in the shop's currency."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    wb = Workbook()
    ws = wb.active
    ws.title = 'Purchase'
    ws.append(TEMPLATE_HEADER)
    for c in ws[1]:
        c.font = Font(bold=True)
    fill = PatternFill('solid', fgColor='FFF4CC')  # the columns to type in
    for p in products:
        ws.append([p.sku, p.name, p.category.name if p.category else '', p.unit, None,
                   float(money.show(p.cost_price)) if p.cost_price else None])
        row = ws.max_row
        # As text, so Excel never shows a long code as 2.00123E+12 or drops leading zeros
        ws.cell(row=row, column=1).number_format = '@'
        ws.cell(row=row, column=5).fill = fill
        ws.cell(row=row, column=6).fill = fill
        ws.cell(row=row, column=6).number_format = '#,##0.##'
    ws.cell(row=1, column=5).fill = fill
    ws.cell(row=1, column=6).fill = fill
    for col, width in zip('ABCDEF', (18, 44, 18, 8, 11, 13)):
        ws.column_dimensions[col].width = width
    ws.freeze_panes = 'A2'
    ws.auto_filter.ref = f'A1:F{max(ws.max_row, 1)}'
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _find_header(rows):
    """The first row (within the first 15) naming Quantity and a SKU or Product column."""
    for index, row in enumerate(rows[:15]):
        mapping = {}
        for col, cell in enumerate(row):
            field = HEADER_ALIASES.get(_norm_header(cell))
            if field and field not in mapping:
                mapping[field] = col
        if 'quantity' in mapping and ('sku' in mapping or 'name' in mapping):
            return index, mapping
    raise ImportFileError(
        'Could not find the header row. The sheet needs a Quantity column and a SKU or Product '
        'column. Download the template to start from one.'
    )


def _code(value):
    """A SKU or barcode cell as text; Excel may have stored a long number as a number."""
    if value is None:
        return ''
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value).strip()


def _name_key(name):
    return ' '.join(str(name).split()).lower()


def _product_summary(p):
    return {
        'id': p.id, 'name': p.name, 'sku': p.sku, 'unit': p.unit, 'stock': p.stock,
        'cost_price': str(p.cost_price), 'primary_image': p.primary_image,
    }


def parse(upload, vendor):
    """
    Read the file and match each row with a quantity to a product.
    Returns {'lines': [...], 'problems': [...], 'skipped': n}. Writes nothing.
    """
    rows = _read_rows(upload)
    header_index, mapping = _find_header(rows)
    data_rows = rows[header_index + 1:]
    if len(data_rows) > MAX_ROWS:
        raise ImportFileError(f'The file has more than {MAX_ROWS} rows. Split it into smaller files.')

    def cell(row, field):
        col = mapping.get(field)
        return row[col] if col is not None and col < len(row) else None

    products = list(Product.objects.filter(vendor=vendor).prefetch_related('images'))
    by_sku = {p.sku.strip().lower(): p for p in products if p.sku}
    by_barcode = {p.barcode: p for p in products if p.barcode}
    by_name = {}
    for p in products:
        if p.is_active:
            by_name.setdefault(_name_key(p.name), []).append(p)

    money = ShopMoney(vendor)
    lines, problems, skipped = [], [], 0
    for offset, row in enumerate(data_rows):
        if not any(str(c).strip() for c in row if c is not None):
            continue
        line_no = header_index + offset + 2  # spreadsheet row number
        sku = _code(cell(row, 'sku'))
        name = ' '.join(str(cell(row, 'name') or '').split())
        qty_cell = cell(row, 'quantity')
        label = name or sku or f'Row {line_no}'

        if qty_cell is None or str(qty_cell).strip() == '':
            skipped += 1  # not in this delivery
            continue
        qty = _decimal(qty_cell)
        if qty == 0:
            skipped += 1
            continue

        def problem(error, candidates=None, **extra):
            problems.append({'row': line_no, 'label': label, 'error': error,
                             'candidates': candidates or [], **extra})

        if qty is None or qty < 0 or qty != qty.to_integral_value():
            problem('Quantity must be a whole number')
            continue
        cost_cell = cell(row, 'unit_cost')
        unit_cost = None
        if cost_cell is not None and str(cost_cell).strip() != '':
            unit_cost = money.store(_decimal(cost_cell))
            if unit_cost is None or unit_cost < 0:
                problem('Unit cost is not a valid amount')
                continue

        product = None
        if sku:
            product = by_sku.get(sku.lower()) or by_barcode.get(sku)
            if product is None and not name:
                problem(f'No product has the SKU {sku}')
                continue
        if product is None:
            matches = by_name.get(_name_key(name), []) if name else []
            if not matches:
                problem(f'No product has the SKU {sku}' if sku else 'No product with this name',
                        quantity=int(qty), unit_cost=str(unit_cost) if unit_cost is not None else None)
                continue
            if len(matches) > 1:
                problem(f'{len(matches)} products have this name. Choose one.',
                        candidates=[_product_summary(p) for p in matches[:MAX_CANDIDATES]],
                        quantity=int(qty), unit_cost=str(unit_cost) if unit_cost is not None else None)
                continue
            product = matches[0]
        if not product.is_active:
            problem(f'{product.name} is archived. Restore it on the Products page first.')
            continue

        lines.append({
            'row': line_no,
            'product': _product_summary(product),
            'quantity': int(qty),
            'unit_cost': str(unit_cost if unit_cost is not None else product.cost_price),
        })

    if not lines and not problems:
        raise ImportFileError('No row has a quantity. Type how many came in under Quantity, then upload again.')
    return {'lines': _combine(lines), 'problems': problems, 'skipped': skipped}


def _combine(lines):
    """The same product on several rows becomes one line; the last row's cost is kept."""
    out = {}
    for line in lines:
        pid = line['product']['id']
        if pid in out:
            out[pid]['quantity'] += line['quantity']
            out[pid]['unit_cost'] = line['unit_cost']
        else:
            out[pid] = dict(line)
    return list(out.values())
