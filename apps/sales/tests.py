from decimal import Decimal
from unittest import mock

from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.users.models import User
from apps.vendors.models import ExchangeRate, Vendor

from .models import Sale


class ReceiptNumberTests(TestCase):
    """Receipt numbers only have to be unique within a shop."""

    def setUp(self):
        self.shop_a = Vendor.objects.create(name='Shop A')
        self.shop_b = Vendor.objects.create(name='Shop B')
        self.seller_a = User.objects.create_user(
            username='sa', email='sa@example.com', password='x', vendor=self.shop_a, role='seller')
        self.seller_b = User.objects.create_user(
            username='sb', email='sb@example.com', password='x', vendor=self.shop_b, role='seller')

    def sale(self, vendor, seller, **extra):
        return Sale.objects.create(
            vendor=vendor, seller=seller, subtotal=Decimal('100'), total=Decimal('100'), **extra)

    def test_two_shops_can_use_the_same_number(self):
        self.sale(self.shop_a, self.seller_a, receipt_number='RCP-1')
        self.sale(self.shop_b, self.seller_b, receipt_number='RCP-1')
        self.assertEqual(Sale.objects.filter(receipt_number='RCP-1').count(), 2)

    def test_same_shop_cannot_reuse_a_number(self):
        self.sale(self.shop_a, self.seller_a, receipt_number='RCP-1')
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.sale(self.shop_a, self.seller_a, receipt_number='RCP-1')

    def test_generated_number_skips_one_already_taken(self):
        taken = self.sale(self.shop_a, self.seller_a).receipt_number
        suffix = int(taken.rsplit('-', 1)[1])
        # First draw repeats the existing number, the second is free
        with mock.patch('apps.sales.models.random.randint', side_effect=[suffix, suffix + 1 if suffix < 99999 else 10000]):
            second = self.sale(self.shop_a, self.seller_a)
        self.assertNotEqual(second.receipt_number, taken)

    def test_clash_at_insert_time_draws_again(self):
        # Simulate another till taking the number between the check and the insert
        taken = self.sale(self.shop_a, self.seller_a).receipt_number
        with mock.patch.object(Sale, '_new_receipt_number', side_effect=[taken, 'RCP-FRESH']):
            second = self.sale(self.shop_a, self.seller_a)
        self.assertEqual(second.receipt_number, 'RCP-FRESH')
        self.assertEqual(Sale.objects.filter(vendor=self.shop_a).count(), 2)


class SalesListDateFilterTests(TestCase):
    """The shop's sales list (administrators) honours start_date / end_date."""

    def setUp(self):
        from datetime import timedelta
        from django.utils import timezone
        from rest_framework.test import APIClient

        self.shop = Vendor.objects.create(name='Shop A')
        self.admin = User.objects.create_user(
            username='adm', email='adm@example.com', password='x', vendor=self.shop, role='admin')
        seller = User.objects.create_user(
            username='sel', email='sel@example.com', password='x', vendor=self.shop, role='seller')
        self.today = timezone.localdate()
        self.recent = Sale.objects.create(vendor=self.shop, seller=seller, subtotal=Decimal('1'), total=Decimal('1'))
        self.old = Sale.objects.create(vendor=self.shop, seller=seller, subtotal=Decimal('1'), total=Decimal('1'))
        Sale.objects.filter(pk=self.old.pk).update(created_at=timezone.now() - timedelta(days=40))
        self.old_day = self.today - timedelta(days=40)
        self.client = APIClient()
        self.client.force_authenticate(self.admin)

    def ids(self, query=''):
        res = self.client.get(f'/api/sales/{query}')
        self.assertEqual(res.status_code, 200, res.content)
        return {row['id'] for row in res.data['results']}

    def test_no_range_returns_everything(self):
        self.assertEqual(self.ids(), {self.recent.id, self.old.id})

    def test_range_limits_the_list(self):
        self.assertEqual(self.ids(f'?start_date={self.today}&end_date={self.today}'), {self.recent.id})
        self.assertEqual(self.ids(f'?end_date={self.old_day}'), {self.old.id})

    def test_impossible_date_is_ignored(self):
        self.assertEqual(self.ids('?start_date=2026-02-31'), {self.recent.id, self.old.id})


class CancelAndEditPermissionTests(TestCase):
    """Only shop administrators can undo or edit a sale; status only changes through actions."""

    def setUp(self):
        from rest_framework.test import APIClient
        from apps.products.models import Product
        from apps.sales.models import SaleItem

        self.shop = Vendor.objects.create(name='Shop A')
        self.admin = User.objects.create_user(
            username='adm', email='adm@example.com', password='x', vendor=self.shop, role='admin')
        self.seller = User.objects.create_user(
            username='sel', email='sel@example.com', password='x', vendor=self.shop, role='seller')
        self.product = Product.objects.create(
            vendor=self.shop, name='Pan', sku='PAN-1', price=Decimal('100'), cost_price=Decimal('60'), stock=5)
        self.sale = Sale.objects.create(
            vendor=self.shop, seller=self.seller, subtotal=Decimal('200'), total=Decimal('200'), status='completed')
        SaleItem.objects.create(sale=self.sale, product=self.product, quantity=2,
                                unit_price=Decimal('100'), total_price=Decimal('200'))
        self.APIClient = APIClient

    def as_user(self, user):
        client = self.APIClient()
        client.force_authenticate(user)
        return client

    def test_seller_cannot_cancel_even_their_own_sale(self):
        res = self.as_user(self.seller).post(f'/api/sales/{self.sale.id}/cancel/')
        self.assertEqual(res.status_code, 403)
        self.sale.refresh_from_db()
        self.assertEqual(self.sale.status, 'completed')

    def test_completed_sale_cannot_be_cancelled(self):
        res = self.as_user(self.admin).post(f'/api/sales/{self.sale.id}/cancel/')
        self.assertEqual(res.status_code, 400)
        self.sale.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(self.sale.status, 'completed')
        self.assertEqual(self.product.stock, 5)

    def test_admin_cancel_of_pending_sale_restores_stock(self):
        Sale.objects.filter(pk=self.sale.pk).update(status='pending')
        res = self.as_user(self.admin).post(f'/api/sales/{self.sale.id}/cancel/')
        self.assertEqual(res.status_code, 200, res.content)
        self.sale.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(self.sale.status, 'cancelled')
        self.assertEqual(self.product.stock, 7)

    def test_seller_cannot_edit_a_sale(self):
        res = self.as_user(self.seller).patch(f'/api/sales/{self.sale.id}/', {'status': 'cancelled'}, format='json')
        self.assertEqual(res.status_code, 403)

    def test_edit_cannot_change_status_or_money(self):
        res = self.as_user(self.admin).patch(
            f'/api/sales/{self.sale.id}/',
            {'status': 'cancelled', 'total': '1.00', 'customer_name': 'Asha'}, format='json')
        self.assertEqual(res.status_code, 200, res.content)
        self.sale.refresh_from_db()
        self.assertEqual(self.sale.status, 'completed')
        self.assertEqual(self.sale.total, Decimal('200'))
        self.assertEqual(self.sale.customer_name, 'Asha')


class CreateResponseTests(TestCase):
    """Ringing up a sale returns what the till needs to show and print the receipt."""

    def test_create_returns_receipt_fields(self):
        from rest_framework.test import APIClient
        from apps.products.models import Product

        shop = Vendor.objects.create(name='Shop A')
        seller = User.objects.create_user(
            username='sel', email='sel@example.com', password='x', vendor=shop, role='seller')
        product = Product.objects.create(
            vendor=shop, name='Pan', sku='PAN-1', price=Decimal('100'), cost_price=Decimal('60'), stock=5)
        client = APIClient()
        client.force_authenticate(seller)
        res = client.post('/api/sales/', {
            'subtotal': '200', 'tax': '0', 'discount': '0', 'total': '200', 'cash_received': '500',
            'items': [{'product': product.id, 'quantity': 2, 'unit_price': '100', 'total_price': '200', 'discount': '0'}],
        }, format='json')
        self.assertEqual(res.status_code, 201, res.content)
        for field in ('id', 'receipt_number', 'status', 'created_at', 'change_amount'):
            self.assertIn(field, res.data)
        self.assertEqual(res.data['status'], 'completed')
        self.assertEqual(Decimal(res.data['change_amount']), Decimal('300'))


class DiscountTests(TestCase):
    """A discount comes off the whole sale; sellers may give up to the shop's limit."""

    def setUp(self):
        from apps.products.models import Product
        self.shop = Vendor.objects.create(name='Shop A', max_seller_discount=10)
        self.admin = User.objects.create_user(
            username='adm', email='adm@example.com', password='x', vendor=self.shop, role='admin')
        self.seller = User.objects.create_user(
            username='sel', email='sel@example.com', password='x', vendor=self.shop, role='seller')
        make = lambda name, price: Product.objects.create(
            vendor=self.shop, name=name, sku=name, price=Decimal(price), cost_price=Decimal('50'), stock=50)
        self.pan, self.cup = make('Pan', '100'), make('Cup', '200')

    def sell(self, user, discount, cash='1000', pan_price='100', **extra):
        from rest_framework.test import APIClient
        client = APIClient()
        client.force_authenticate(user)
        # 1 x 100 + 1 x 200 = 300
        return client.post('/api/sales/', {
            'subtotal': '300', 'tax': '0', 'discount': discount, 'total': str(300 - int(discount)), 'cash_received': cash,
            'items': [
                {'product': self.pan.id, 'quantity': 1, 'unit_price': pan_price},
                {'product': self.cup.id, 'quantity': 1, 'unit_price': '200'},
            ], **extra,
        }, format='json')

    def test_seller_within_the_limit(self):
        res = self.sell(self.seller, '30')
        self.assertEqual(res.status_code, 201, res.content)
        sale = Sale.objects.get(pk=res.data['id'])
        self.assertEqual((sale.subtotal, sale.discount, sale.total), (Decimal('300'), Decimal('30'), Decimal('270')))
        self.assertEqual(sale.change_amount, Decimal('730'))
        # Each product carries its share
        self.assertEqual(sale.items.get(product=self.pan).total_price, Decimal('90'))
        self.assertEqual(sale.items.get(product=self.cup).total_price, Decimal('180'))

    def test_seller_over_the_limit_is_refused(self):
        res = self.sell(self.seller, '31')
        self.assertEqual(res.status_code, 400)
        self.assertIn('10%', str(res.data))
        self.assertEqual(Sale.objects.count(), 0)

    def test_a_zero_limit_means_sellers_have_no_limit(self):
        self.shop.max_seller_discount = 0
        self.shop.save()
        self.assertEqual(self.sell(self.seller, '200').status_code, 201)
        self.assertEqual(self.sell_lines(self.seller, '50', '100').status_code, 201)

    def test_seller_cannot_lower_the_price_instead(self):
        self.assertEqual(self.sell(self.seller, '0', pan_price='10').status_code, 400)

    def test_admin_has_no_limit_but_cannot_go_below_zero(self):
        self.assertEqual(self.sell(self.admin, '200').status_code, 201)
        self.assertEqual(self.sell(self.admin, '301').status_code, 400)
        self.assertEqual(self.sell(self.admin, '-5').status_code, 400)

    def test_cash_is_checked_against_the_discounted_total(self):
        self.assertEqual(self.sell(self.seller, '30', cash='270').status_code, 201)
        self.assertEqual(self.sell(self.seller, '30', cash='269').status_code, 400)

    def test_shares_add_up_exactly(self):
        from apps.sales.serializers import split_discount
        shares = split_discount(Decimal('100'), [Decimal('1')] * 3)
        self.assertEqual(sum(shares), Decimal('100'))

    def sell_lines(self, user, pan_off, cup_off, discount='0', cash='1000'):
        from rest_framework.test import APIClient
        client = APIClient()
        client.force_authenticate(user)
        total = 300 - int(pan_off) - int(cup_off) - int(discount)
        return client.post('/api/sales/', {
            'subtotal': '300', 'tax': '0', 'discount': discount, 'total': str(total), 'cash_received': cash,
            'items': [
                {'product': self.pan.id, 'quantity': 1, 'unit_price': '100', 'discount': pan_off},
                {'product': self.cup.id, 'quantity': 1, 'unit_price': '200', 'discount': cup_off},
            ],
        }, format='json')

    def test_discount_on_one_product(self):
        res = self.sell_lines(self.seller, '20', '0')
        self.assertEqual(res.status_code, 201, res.content)
        sale = Sale.objects.get(pk=res.data['id'])
        self.assertEqual((sale.discount, sale.total), (Decimal('20'), Decimal('280')))
        # It stays on that product, not shared out
        self.assertEqual(sale.items.get(product=self.pan).total_price, Decimal('80'))
        self.assertEqual(sale.items.get(product=self.cup).total_price, Decimal('200'))

    def test_product_and_sale_discounts_together(self):
        res = self.sell_lines(self.admin, '50', '0', discount='25')
        self.assertEqual(res.status_code, 201, res.content)
        sale = Sale.objects.get(pk=res.data['id'])
        self.assertEqual((sale.discount, sale.total), (Decimal('75'), Decimal('225')))
        # The sale's 25 is shared 50:200 over what is left of each line
        self.assertEqual(sale.items.get(product=self.pan).total_price, Decimal('45'))
        self.assertEqual(sale.items.get(product=self.cup).total_price, Decimal('180'))
        # Which product was discounted by hand is kept apart from the shared discount
        self.assertEqual(sale.items.get(product=self.pan).line_discount, Decimal('50'))
        self.assertEqual(sale.items.get(product=self.cup).line_discount, Decimal('0'))
        lines = {i['product']: i['line_discount'] for i in self.client_detail(sale)['items']}
        self.assertEqual(Decimal(lines[self.pan.id]), Decimal('50'))

    def client_detail(self, sale):
        from rest_framework.test import APIClient
        client = APIClient()
        client.force_authenticate(self.admin)
        return client.get(f'/api/sales/{sale.id}/').data

    def test_seller_limit_counts_product_discounts(self):
        # 10% of 300 is 30, across every line and the sale together
        self.assertEqual(self.sell_lines(self.seller, '20', '10').status_code, 201)
        self.assertEqual(self.sell_lines(self.seller, '20', '0', discount='11').status_code, 400)

    def test_product_discount_cannot_exceed_its_price(self):
        self.assertEqual(self.sell_lines(self.admin, '101', '0').status_code, 400)
        self.assertEqual(self.sell_lines(self.admin, '-1', '0').status_code, 400)
        self.assertEqual(Sale.objects.count(), 0)


class AdminSellingTests(TestCase):
    """Administrators can ring up sales, and then show up in seller performance."""

    def test_admin_sale_is_recorded_and_ranked(self):
        from rest_framework.test import APIClient
        from apps.products.models import Product

        shop = Vendor.objects.create(name='Shop A')
        admin = User.objects.create_user(
            username='adm', email='adm@example.com', password='x', vendor=shop, role='admin')
        idle_admin = User.objects.create_user(
            username='adm2', email='adm2@example.com', password='x', vendor=shop, role='admin')
        product = Product.objects.create(
            vendor=shop, name='Pan', sku='PAN-1', price=Decimal('100'), cost_price=Decimal('60'), stock=5)
        client = APIClient()
        client.force_authenticate(admin)
        res = client.post('/api/sales/', {
            'subtotal': '100', 'tax': '0', 'discount': '0', 'total': '100', 'cash_received': '100',
            'items': [{'product': product.id, 'quantity': 1, 'unit_price': '100', 'total_price': '100', 'discount': '0'}],
        }, format='json')
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual(Sale.objects.get(pk=res.data['id']).seller, admin)

        report = client.get('/api/reports/sellers/')
        self.assertEqual(report.status_code, 200, report.content)
        rows = report.data.get('sellers', report.data) if isinstance(report.data, dict) else report.data
        emails = {r['email'] for r in rows}
        self.assertIn(admin.email, emails)
        self.assertNotIn(idle_admin.email, emails)  # admins who never sold stay out


class DashboardTodayTests(TestCase):
    """The dashboard's revenue tile counts only today's completed sales."""

    def test_today_block(self):
        from datetime import timedelta
        from django.utils import timezone
        from rest_framework.test import APIClient

        shop = Vendor.objects.create(name='Shop A')
        admin = User.objects.create_user(
            username='adm', email='adm@example.com', password='x', vendor=shop, role='admin')

        def sale(total, status='completed', days_ago=0):
            s = Sale.objects.create(vendor=shop, seller=admin, subtotal=Decimal(total), total=Decimal(total), status=status)
            if days_ago:
                Sale.objects.filter(pk=s.pk).update(created_at=timezone.now() - timedelta(days=days_ago))

        sale('100')
        sale('50')
        sale('999', status='cancelled')   # not revenue
        sale('200', days_ago=1)           # yesterday
        sale('700', days_ago=10)          # older

        client = APIClient()
        client.force_authenticate(admin)
        res = client.get('/api/reports/dashboard/')
        self.assertEqual(res.status_code, 200, res.content)
        today = res.data['today']
        self.assertEqual(today['revenue'], 150.0)
        self.assertEqual(today['sales'], 2)
        self.assertEqual(today['yesterday_revenue'], 200.0)
        self.assertEqual(res.data['total_revenue'], 1050.0)  # all-time figure unchanged


class SalesSummaryTests(TestCase):
    """The sales list's totals cover the whole period (every page), with the period before."""

    def setUp(self):
        from datetime import timedelta
        from django.utils import timezone
        from apps.users.models import User
        from apps.vendors.models import Vendor
        from rest_framework.test import APIClient
        self.shop = Vendor.objects.create(name='Shop S')
        self.admin = User.objects.create_user(username='sa', email='sa@example.com', password='x', vendor=self.shop, role='admin')
        self.today = timezone.localdate()
        now = timezone.now()
        # 25 completed sales today (more than one page), one cancelled, and 2 yesterday
        for i in range(25):
            self._sale(10, now)
        self._sale(999, now, status='cancelled')
        for i in range(2):
            self._sale(50, now - timedelta(days=1))
        self.client = APIClient()
        self.client.force_authenticate(self.admin)

    def _sale(self, total, when, status='completed'):
        sale = Sale.objects.create(vendor=self.shop, seller=self.admin, subtotal=total, total=total, status=status, payment_method='cash')
        Sale.objects.filter(pk=sale.pk).update(created_at=when)

    def test_today_totals_cover_every_page_and_compare_with_yesterday(self):
        day = self.today.isoformat()
        res = self.client.get('/api/sales/', {'start_date': day, 'end_date': day})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(len(res.data['results']), 20)  # one page
        summary = res.data['summary']
        self.assertEqual(summary['sales'], 25)
        self.assertEqual(summary['revenue'], 250)
        self.assertEqual(summary['average'], 10)
        self.assertEqual(summary['previous_revenue'], 100)
        self.assertEqual(summary['change'], 150.0)

    def test_all_time_has_no_comparison(self):
        summary = self.client.get('/api/sales/').data['summary']
        self.assertEqual(summary['sales'], 27)
        self.assertIsNone(summary['change'])


class DollarPaymentTests(TestCase):
    """Dollar cash at the till: the books stay in TZS and the sale keeps its own rate."""

    def setUp(self):
        from rest_framework.test import APIClient
        from apps.categories.models import Category
        from apps.products.models import Product

        self.shop = Vendor.objects.create(name='Shop A')
        # The till goes by the buying rate, not the middle one
        ExchangeRate.objects.create(currency='USD', rate=Decimal('2613'), buying=Decimal('2600'))
        seller = User.objects.create_user(
            username='sel', email='sel@example.com', password='x', vendor=self.shop, role='seller')
        category = Category.objects.create(vendor=self.shop, name='Pans')
        self.product = Product.objects.create(
            vendor=self.shop, name='Pan', sku='P1', category=category,
            price=Decimal('45000'), cost_price=Decimal('30000'), stock=10)
        self.client = APIClient()
        self.client.force_authenticate(seller)

    def sell(self, **extra):
        return self.client.post('/api/sales/', {
            'customer_name': 'Walk-in', 'subtotal': '45000', 'total': '45000', **extra,
            'items': [{'product': self.product.id, 'quantity': 1, 'unit_price': '45000'}],
        }, format='json')

    def test_dollars_are_recorded_at_the_saved_rate(self):
        # A cash_received sent along with dollars is not trusted
        res = self.sell(cash_currency='USD', cash_tendered='20', exchange_rate='2600', cash_received='999999')
        self.assertEqual(res.status_code, 201, res.content)
        sale = Sale.objects.get()
        self.assertEqual((sale.cash_currency, sale.cash_tendered, sale.exchange_rate), ('USD', 20, 2600))
        self.assertEqual((sale.total, sale.cash_received, sale.change_amount), (45000, 52000, 7000))
        self.assertEqual(sale.status, 'completed')

    def test_the_exact_amount_shown_in_dollars_pays_in_full(self):
        # 45,000 / 2,600 = 17.3077, shown as $17.31; a price can also round down, as 45,040 does to $17.32
        for total, tendered in (('45000', '17.31'), ('45040', '17.32')):
            Product = type(self.product)
            Product.objects.update(price=Decimal(total))
            res = self.client.post('/api/sales/', {
                'customer_name': 'Walk-in', 'subtotal': total, 'total': total,
                'cash_currency': 'USD', 'cash_tendered': tendered, 'exchange_rate': '2600',
                'items': [{'product': self.product.id, 'quantity': 1, 'unit_price': total}],
            }, format='json')
            self.assertEqual(res.status_code, 201, res.content)
            sale = Sale.objects.latest('id')
            self.assertEqual((sale.change_amount, sale.cash_received, sale.status), (0, Decimal(total), 'completed'))

    def test_a_later_rate_leaves_the_sale_alone(self):
        self.sell(cash_currency='USD', cash_tendered='20', exchange_rate='2600')
        ExchangeRate.objects.update(buying=Decimal('3000'))
        sale = Sale.objects.get()
        self.assertEqual((sale.exchange_rate, sale.cash_received), (2600, 52000))

    def test_refused_when_short_outdated_or_not_accepted(self):
        self.assertEqual(self.sell(cash_currency='USD', cash_tendered='17.30', exchange_rate='2600').status_code, 400)
        self.assertEqual(self.sell(cash_currency='USD', cash_tendered='20', exchange_rate='2500').status_code, 400)
        self.assertEqual(self.sell(cash_currency='USD', exchange_rate='2600').status_code, 400)
        ExchangeRate.objects.update(rate=None, buying=None)
        self.assertEqual(self.sell(cash_currency='USD', cash_tendered='20', exchange_rate='2600').status_code, 400)
        self.assertEqual(Sale.objects.count(), 0)

    def test_shilling_sales_still_work_and_note_the_rate(self):
        res = self.sell(cash_received='50000')
        self.assertEqual(res.status_code, 201, res.content)
        sale = Sale.objects.get()
        self.assertEqual((sale.cash_currency, sale.cash_tendered, sale.change_amount), ('TZS', 50000, 5000))
        self.assertEqual(sale.exchange_rate, 2600)
