from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.inventory.models import InventoryTransaction
from apps.products.models import Product
from apps.users.models import User
from apps.vendors.models import Vendor

from .models import Purchase, Supplier


class PurchaseFixture(TestCase):
    def setUp(self):
        self.shop = Vendor.objects.create(name='Shop A')
        self.other_shop = Vendor.objects.create(name='Shop B')
        self.admin = User.objects.create_user(
            username='adm', email='adm@example.com', password='x', vendor=self.shop, role='admin')
        self.seller = User.objects.create_user(
            username='sel', email='sel@example.com', password='x', vendor=self.shop, role='seller')
        self.other_admin = User.objects.create_user(
            username='adm-b', email='adm-b@example.com', password='x', vendor=self.other_shop, role='admin')
        self.pan = Product.objects.create(
            vendor=self.shop, name='Pan', sku='PAN-1', price=Decimal('100'), cost_price=Decimal('60'), stock=5)
        self.pot = Product.objects.create(
            vendor=self.shop, name='Pot', sku='POT-1', price=Decimal('200'), cost_price=Decimal('120'), stock=0)
        self.supplier = Supplier.objects.create(vendor=self.shop, name='Kariakoo Wholesale')
        self.today = timezone.localdate()

    def client_for(self, user):
        c = APIClient()
        c.force_authenticate(user)
        return c

    def buy(self, client=None, **overrides):
        body = {
            'supplier': self.supplier.id,
            'purchase_date': str(self.today),
            'invoice_number': 'INV-77',
            'items': [
                {'product': self.pan.id, 'quantity': 10, 'unit_cost': '55.00'},
                {'product': self.pot.id, 'quantity': 4, 'unit_cost': '125.00'},
            ],
        }
        body.update(overrides)
        return (client or self.client_for(self.admin)).post('/api/purchases/', body, format='json')


class ReceiveTests(PurchaseFixture):
    def test_purchase_adds_stock_updates_cost_and_logs_movement(self):
        res = self.buy(amount_paid='300')
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual(res.data['reference'], 'PUR-00001')
        self.assertEqual(Decimal(res.data['total']), Decimal('1050'))   # 10*55 + 4*125
        self.assertEqual(Decimal(res.data['amount_paid']), Decimal('300'))
        self.assertEqual(Decimal(res.data['balance']), Decimal('750'))
        self.assertEqual(res.data['payment_status'], 'partial')
        self.assertEqual(len(res.data['items']), 2)

        self.pan.refresh_from_db()
        self.pot.refresh_from_db()
        self.assertEqual(self.pan.stock, 15)
        self.assertEqual(self.pan.cost_price, Decimal('55'))
        self.assertEqual(self.pan.supplier, self.supplier)  # had none, so it takes this one
        self.assertEqual(self.pot.stock, 4)
        moves = InventoryTransaction.objects.filter(reference_number='PUR-00001', transaction_type='purchase')
        self.assertEqual(moves.count(), 2)

    def test_numbers_count_up_per_shop(self):
        self.assertEqual(self.buy().data['reference'], 'PUR-00001')
        self.assertEqual(self.buy().data['reference'], 'PUR-00002')
        # Another shop starts its own sequence
        sup_b = Supplier.objects.create(vendor=self.other_shop, name='B Supplies')
        prod_b = Product.objects.create(vendor=self.other_shop, name='Cup', sku='C', price=1, cost_price=1, stock=0)
        res = self.client_for(self.other_admin).post('/api/purchases/', {
            'supplier': sup_b.id, 'purchase_date': str(self.today),
            'items': [{'product': prod_b.id, 'quantity': 1, 'unit_cost': '1'}],
        }, format='json')
        self.assertEqual(res.data['reference'], 'PUR-00001')

    def test_rejects_bad_input(self):
        self.assertEqual(self.buy(items=[]).status_code, 400)
        self.assertEqual(self.buy(amount_paid='999999').status_code, 400)
        self.assertEqual(self.buy(purchase_date=str(self.today + timedelta(days=1))).status_code, 400)
        dup = [{'product': self.pan.id, 'quantity': 1, 'unit_cost': '1'}] * 2
        self.assertEqual(self.buy(items=dup).status_code, 400)
        self.supplier.is_active = False
        self.supplier.save()
        self.assertEqual(self.buy().status_code, 400)
        # Nothing was received by the rejected attempts
        self.pan.refresh_from_db()
        self.assertEqual(self.pan.stock, 5)

    def test_other_shops_products_and_suppliers_are_refused(self):
        sup_b = Supplier.objects.create(vendor=self.other_shop, name='B Supplies')
        prod_b = Product.objects.create(vendor=self.other_shop, name='Cup', sku='C', price=1, cost_price=1, stock=0)
        self.assertEqual(self.buy(supplier=sup_b.id).status_code, 400)
        self.assertEqual(self.buy(items=[{'product': prod_b.id, 'quantity': 1, 'unit_cost': '1'}]).status_code, 400)
        prod_b.refresh_from_db()
        self.assertEqual(prod_b.stock, 0)


class PaymentAndListTests(PurchaseFixture):
    def test_payments_up_to_the_balance(self):
        pid = self.buy().data['id']
        c = self.client_for(self.admin)
        url = f'/api/purchases/{pid}/payments/'
        self.assertEqual(c.post(url, {'amount': '2000', 'paid_on': str(self.today)}, format='json').status_code, 400)
        res = c.post(url, {'amount': '1050', 'paid_on': str(self.today), 'method': 'bank'}, format='json')
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual(res.data['payment_status'], 'paid')
        self.assertEqual(c.post(url, {'amount': '1', 'paid_on': str(self.today)}, format='json').status_code, 400)

    def test_filters_and_summary(self):
        paid = self.buy(amount_paid='1050').data['id']
        owing = self.buy().data['id']
        c = self.client_for(self.admin)
        ids = lambda q: {r['id'] for r in c.get(f'/api/purchases/{q}').data['results']}
        self.assertEqual(ids('?payment_status=paid'), {paid})
        self.assertEqual(ids('?payment_status=unpaid'), {owing})
        self.assertEqual(ids('?search=Pot'), {paid, owing})
        s = c.get('/api/purchases/summary/').data
        self.assertEqual(Decimal(s['total']), Decimal('2100'))
        self.assertEqual(Decimal(s['owed_all']), Decimal('1050'))
        self.assertEqual(s['owing_count'], 1)

        sup = c.get(f'/api/purchases/suppliers/{self.supplier.id}/').data
        self.assertEqual(sup['purchases_count'], 2)
        self.assertEqual(Decimal(sup['balance']), Decimal('1050'))

    def test_items_cannot_be_changed_and_purchases_cannot_be_deleted(self):
        pid = self.buy().data['id']
        c = self.client_for(self.admin)
        res = c.patch(f'/api/purchases/{pid}/', {'invoice_number': 'INV-78', 'total': '1'}, format='json')
        self.assertEqual(res.status_code, 200, res.content)
        p = Purchase.objects.get(pk=pid)
        self.assertEqual(p.invoice_number, 'INV-78')
        self.assertEqual(p.total, Decimal('1050'))
        self.assertEqual(c.delete(f'/api/purchases/{pid}/').status_code, 405)

    def test_supplier_with_purchases_cannot_be_deleted(self):
        self.buy()
        res = self.client_for(self.admin).delete(f'/api/purchases/suppliers/{self.supplier.id}/')
        self.assertEqual(res.status_code, 400)

    def test_duplicate_supplier_name_is_refused(self):
        res = self.client_for(self.admin).post('/api/purchases/suppliers/', {'name': '  kariakoo   wholesale '}, format='json')
        self.assertEqual(res.status_code, 400)


class AccessTests(PurchaseFixture):
    def test_sellers_have_no_access(self):
        c = self.client_for(self.seller)
        self.assertEqual(c.get('/api/purchases/').status_code, 403)
        self.assertEqual(c.get('/api/purchases/suppliers/').status_code, 403)
        self.assertEqual(self.buy(client=c).status_code, 403)

    def test_shops_cannot_see_each_others_purchases(self):
        pid = self.buy().data['id']
        c = self.client_for(self.other_admin)
        self.assertEqual(c.get(f'/api/purchases/{pid}/').status_code, 404)
        self.assertEqual(c.get('/api/purchases/').data['count'], 0)
        self.assertEqual(c.get(f'/api/purchases/suppliers/{self.supplier.id}/').status_code, 404)


class UsualSupplierTests(PurchaseFixture):
    def test_a_purchase_keeps_the_supplier_chosen_on_the_product(self):
        usual = Supplier.objects.create(vendor=self.shop, name='Usual One')
        self.pan.supplier = usual
        self.pan.save()
        body = {
            'supplier': self.supplier.id, 'purchase_date': str(self.today),
            'items': [{'product': self.pan.id, 'quantity': 2, 'unit_cost': '50'}],
        }
        res = self.client_for(self.admin).post('/api/purchases/', body, format='json')
        self.assertEqual(res.status_code, 201, res.content)
        self.pan.refresh_from_db()
        self.assertEqual(self.pan.supplier, usual)


class NoSupplierTests(PurchaseFixture):
    def test_purchase_without_supplier(self):
        old = Supplier.objects.create(vendor=self.shop, name='Old Supplier')
        self.pan.supplier = old
        self.pan.save()
        body = {
            'purchase_date': str(self.today),
            'items': [{'product': self.pan.id, 'quantity': 3, 'unit_cost': '50'}],
        }
        res = self.client_for(self.admin).post('/api/purchases/', body, format='json')
        self.assertEqual(res.status_code, 201, res.content)
        self.assertIsNone(res.data['supplier'])
        self.assertIsNone(res.data['supplier_name'])
        self.pan.refresh_from_db()
        self.assertEqual(self.pan.stock, 8)
        self.assertEqual(self.pan.supplier, old)  # left alone

        # Explicit null works too, and the list/summary cope with it
        body['supplier'] = None
        self.assertEqual(self.client_for(self.admin).post('/api/purchases/', body, format='json').status_code, 201)
        c = self.client_for(self.admin)
        self.assertEqual(c.get('/api/purchases/?search=Pan').data['count'], 2)
        self.assertEqual(c.get('/api/purchases/summary/').status_code, 200)

    def test_supplier_can_be_added_later(self):
        res = self.client_for(self.admin).post('/api/purchases/', {
            'purchase_date': str(self.today),
            'items': [{'product': self.pan.id, 'quantity': 1, 'unit_cost': '50'}],
        }, format='json')
        pid = res.data['id']
        c = self.client_for(self.admin)
        upd = c.patch(f'/api/purchases/{pid}/', {'supplier': self.supplier.id}, format='json')
        self.assertEqual(upd.status_code, 200, upd.content)
        self.assertEqual(upd.data['supplier_name'], 'Kariakoo Wholesale')
        self.assertEqual(c.patch(f'/api/purchases/{pid}/', {'supplier': None}, format='json').data['supplier'], None)


class PurchaseFileTests(PurchaseFixture):
    """A template of the shop's products, filled with quantities, fills a new purchase."""

    def setUp(self):
        super().setUp()
        from apps.categories.models import Category
        self.cups = Category.objects.create(vendor=self.shop, name='Cups')
        self.pan.supplier = self.supplier
        self.pan.save()
        self.cup = Product.objects.create(
            vendor=self.shop, name='Cream cup', sku='2001234567890', barcode='2001234567890', category=self.cups,
            price=Decimal('50'), cost_price=Decimal('25'), stock=20, min_stock=5)
        self.admin_client = self.client_for(self.admin)

    def template(self, **params):
        import io
        from openpyxl import load_workbook
        res = self.admin_client.get('/api/purchases/import_template/', params)
        self.assertEqual(res.status_code, 200)
        return [list(r) for r in load_workbook(io.BytesIO(res.content)).active.iter_rows(values_only=True)]

    def upload(self, rows, header=('SKU', 'Product', 'Category', 'Unit', 'Quantity', 'Unit cost')):
        import io
        from openpyxl import Workbook
        from django.core.files.uploadedfile import SimpleUploadedFile
        wb = Workbook()
        ws = wb.active
        ws.append(list(header))
        for r in rows:
            ws.append(r)
        buf = io.BytesIO()
        wb.save(buf)
        return self.admin_client.post('/api/purchases/import_preview/',
                                      {'file': SimpleUploadedFile('d.xlsx', buf.getvalue())}, format='multipart')

    def test_template_lists_products_with_their_skus_and_filters(self):
        rows = self.template()
        self.assertEqual(rows[0], ['SKU', 'Product', 'Category', 'Unit', 'Quantity', 'Unit cost'])
        self.assertEqual([r[0] for r in rows[1:]], ['2001234567890', 'PAN-1', 'POT-1'])  # Cups first, then no category
        self.assertEqual([r[0] for r in self.template(supplier=self.supplier.id)[1:]], ['PAN-1'])
        self.assertEqual([r[0] for r in self.template(category=self.cups.id)[1:]], ['2001234567890'])
        # Pan 5 <= 5 and Pot 0 <= 5 are low; the cup (20) is not
        self.assertEqual([r[0] for r in self.template(low_stock='true')[1:]], ['PAN-1', 'POT-1'])
        res = self.admin_client.get('/api/purchases/template_count/', {'supplier': self.supplier.id})
        self.assertEqual(res.data, {'count': 1})

    def test_files_are_in_the_shops_currency(self):
        from apps.vendors.models import ExchangeRate
        ExchangeRate.objects.create(currency='USD', rate=Decimal('2513'), buying=Decimal('2500'))
        self.shop.currency = 'USD'
        self.shop.save()
        self.cup.cost_price = Decimal('5000')
        self.cup.save()
        self.assertEqual(self.template(category=self.cups.id)[1][5], 2)
        res = self.upload([['2001234567890', 'Cream cup', 'Cups', 'pcs', 3, 1.5]])
        self.assertEqual(Decimal(res.data['lines'][0]['unit_cost']), Decimal('3750'))

    def test_several_suppliers_and_categories_can_be_chosen(self):
        from apps.categories.models import Category
        other = Supplier.objects.create(vendor=self.shop, name='Mohamed')
        self.cup.supplier = other
        self.cup.save()
        pans = Category.objects.create(vendor=self.shop, name='Pans')
        self.pan.category = pans
        self.pan.save()

        def skus(**params):
            return [r[0] for r in self.template(**params)[1:]]
        self.assertEqual(skus(supplier=f'{self.supplier.id},{other.id}'), ['2001234567890', 'PAN-1'])
        self.assertEqual(skus(supplier='none'), ['POT-1'])  # products with no supplier yet
        self.assertEqual(skus(supplier=f'{self.supplier.id},none'), ['PAN-1', 'POT-1'])
        self.assertEqual(skus(category=f'{self.cups.id},{pans.id}'), ['2001234567890', 'PAN-1'])
        self.assertEqual(skus(category='none'), ['POT-1'])
        # Suppliers and categories narrow together
        self.assertEqual(skus(supplier=f'{self.supplier.id},{other.id}', category=str(pans.id)), ['PAN-1'])

    def test_template_leaves_out_archived_and_other_shops_products(self):
        self.pot.is_active = False
        self.pot.save()
        Product.objects.create(vendor=self.other_shop, name='Theirs', sku='X-1', price=1, cost_price=1)
        self.assertEqual([r[0] for r in self.template()[1:]], ['2001234567890', 'PAN-1'])

    def test_filled_template_gives_lines_and_skips_empty_rows(self):
        res = self.upload([
            ['2001234567890', 'Cream cup', 'Cups', 'pcs', 20, 27],
            ['PAN-1', 'Pan', '', 'pcs', 12, None],   # no cost: the current cost price
            ['POT-1', 'Pot', '', 'pcs', None, 120],  # didn't come
        ])
        self.assertEqual(res.status_code, 200, res.content)
        lines = {l['product']['id']: l for l in res.data['lines']}
        self.assertEqual((lines[self.cup.id]['quantity'], Decimal(lines[self.cup.id]['unit_cost'])), (20, Decimal('27')))
        self.assertEqual((lines[self.pan.id]['quantity'], Decimal(lines[self.pan.id]['unit_cost'])), (12, Decimal('60')))
        self.assertNotIn(self.pot.id, lines)
        self.assertEqual(res.data['skipped'], 1)
        self.assertEqual(res.data['problems'], [])
        self.assertEqual(Purchase.objects.count(), 0)  # nothing saved

    def test_sku_typed_as_a_number_by_excel_still_matches(self):
        res = self.upload([[2001234567890, 'Cream cup', '', '', 3, 25]])
        self.assertEqual(res.data['lines'][0]['product']['id'], self.cup.id)

    def test_rows_without_sku_match_by_name_only_when_unique(self):
        Product.objects.create(vendor=self.shop, name='Pot', sku='POT-2', price=1, cost_price=1)
        res = self.upload([
            ['', 'cream  CUP', '', '', 2, 25],
            ['', 'Pot', '', '', 4, 100],
            ['', 'Kettle', '', '', 1, 10],
        ])
        self.assertEqual([l['product']['id'] for l in res.data['lines']], [self.cup.id])
        pot, kettle = res.data['problems']
        self.assertEqual(sorted(c['sku'] for c in pot['candidates']), ['POT-1', 'POT-2'])
        self.assertEqual((pot['quantity'], Decimal(pot['unit_cost'])), (4, Decimal('100')))
        self.assertEqual((kettle['label'], kettle['candidates']), ('Kettle', []))

    def test_bad_rows_are_reported(self):
        res = self.upload([
            ['NOPE', '', '', '', 2, 10],
            ['PAN-1', '', '', '', 2.5, 10],
            ['POT-1', '', '', '', 2, 'abc'],
        ])
        self.assertEqual(res.data['lines'], [])
        self.assertEqual([p['row'] for p in res.data['problems']], [2, 3, 4])
        self.assertIn('NOPE', res.data['problems'][0]['error'])

    def test_same_product_twice_becomes_one_line(self):
        res = self.upload([['PAN-1', '', '', '', 2, 50], ['PAN-1', '', '', '', 3, 55]])
        self.assertEqual(len(res.data['lines']), 1)
        self.assertEqual((res.data['lines'][0]['quantity'], Decimal(res.data['lines'][0]['unit_cost'])), (5, Decimal('55')))

    def test_archived_and_other_shops_products_are_not_matched(self):
        self.pot.is_active = False
        self.pot.save()
        Product.objects.create(vendor=self.other_shop, name='Theirs', sku='X-1', price=1, cost_price=1)
        res = self.upload([['POT-1', '', '', '', 1, 1], ['X-1', '', '', '', 1, 1]])
        self.assertEqual(res.data['lines'], [])
        self.assertIn('archived', res.data['problems'][0]['error'])
        self.assertIn('X-1', res.data['problems'][1]['error'])

    def test_a_file_with_no_quantities_or_no_header_is_refused(self):
        self.assertEqual(self.upload([['PAN-1', 'Pan', '', '', None, 60]]).status_code, 400)
        self.assertEqual(self.upload([['x', 'y']], header=('Foo', 'Bar')).status_code, 400)

    def test_sellers_cannot_use_it(self):
        c = self.client_for(self.seller)
        self.assertEqual(c.get('/api/purchases/import_template/').status_code, 403)
        self.assertEqual(c.post('/api/purchases/import_preview/', {}, format='multipart').status_code, 403)
