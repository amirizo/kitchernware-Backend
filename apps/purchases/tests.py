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
        self.assertEqual(self.pan.supplier, 'Kariakoo Wholesale')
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


class NoSupplierTests(PurchaseFixture):
    def test_purchase_without_supplier(self):
        self.pan.supplier = 'Old Supplier'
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
        self.assertEqual(self.pan.supplier, 'Old Supplier')  # left alone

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
