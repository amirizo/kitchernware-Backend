import logging
from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from unittest import mock

from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.categories.models import Category
from apps.expenses.models import Expense
from apps.products.models import Product
from apps.sales.models import Sale
from apps.users.models import User

from . import exchange
from .models import ExchangeRate, Vendor

PASSWORD = 'S3cure-pass-123'


def make_user(vendor, role, email):
    user = User(vendor=vendor, role=role, email=email, username=email.split('@')[0])
    user.set_password(PASSWORD)
    user.save()
    return user


class ShopFixture(TestCase):
    """Two shops with the same shape, so every check can look for leaks in both directions."""

    def setUp(self):
        self.shops = {}
        for key in ('a', 'b'):
            vendor = Vendor.objects.create(name=f'Shop {key.upper()}')
            category = Category.objects.create(vendor=vendor, name='Cookware')
            self.shops[key] = {
                'vendor': vendor,
                'admin': make_user(vendor, 'admin', f'admin-{key}@example.com'),
                'seller': make_user(vendor, 'seller', f'seller-{key}@example.com'),
                'category': category,
                # Same SKU in both shops on purpose
                'product': Product.objects.create(
                    vendor=vendor, name=f'Pan {key}', sku='PAN-1', category=category,
                    price=Decimal('100'), cost_price=Decimal('60'), stock=10,
                ),
            }
        self.platform = User(email='root@example.com', username='root', role='superadmin')
        self.platform.set_password(PASSWORD)
        self.platform.save()

    def client_for(self, user):
        client = APIClient()
        res = client.post('/api/auth/login/', {'email': user.email, 'password': PASSWORD}, format='json')
        self.assertEqual(res.status_code, 200, res.content)
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {res.data['access']}")
        return client

    @staticmethod
    def ids(res):
        data = res.data
        rows = data['results'] if isinstance(data, dict) and 'results' in data else data
        return {row['id'] for row in rows}


class IsolationTests(ShopFixture):
    def test_login_returns_shop(self):
        res = APIClient().post('/api/auth/login/', {'email': 'admin-a@example.com', 'password': PASSWORD}, format='json')
        self.assertEqual(res.data['user']['vendor']['id'], self.shops['a']['vendor'].id)

    def test_lists_only_show_own_shop(self):
        a, b = self.shops['a'], self.shops['b']
        client = self.client_for(a['admin'])
        self.assertEqual(self.ids(client.get('/api/products/')), {a['product'].id})
        self.assertEqual(self.ids(client.get('/api/categories/')), {a['category'].id})
        self.assertEqual(self.ids(client.get('/api/users/')), {a['admin'].id, a['seller'].id})
        self.assertEqual(client.get(f"/api/products/{b['product'].id}/").status_code, 404)
        self.assertEqual(client.get(f"/api/users/{b['admin'].id}/").status_code, 404)
        self.assertEqual(client.get(f"/api/categories/{b['category'].id}/insights/").status_code, 404)
        self.assertEqual(client.get(f"/api/products/barcode/?code={b['product'].barcode}").status_code, 404)

    def test_cannot_link_to_another_shops_records(self):
        a, b = self.shops['a'], self.shops['b']
        admin = self.client_for(a['admin'])
        res = admin.post('/api/products/', {
            'name': 'Pot', 'sku': 'POT-1', 'price': '50', 'cost_price': '30', 'stock': 1,
            'category': b['category'].id,
        })
        self.assertEqual(res.status_code, 400, res.content)
        self.assertIn('category', res.data['error']['field_errors'])

        seller = self.client_for(a['seller'])
        res = seller.post('/api/sales/', {
            'subtotal': '100', 'total': '100', 'cash_received': '100',
            'items': [{'product': b['product'].id, 'quantity': 1, 'unit_price': '100', 'total_price': '100'}],
        }, format='json')
        self.assertEqual(res.status_code, 400, res.content)
        self.assertIn('does not exist', str(res.content))
        b['product'].refresh_from_db()
        self.assertEqual(b['product'].stock, 10)

    def test_sale_is_stamped_with_sellers_shop(self):
        a = self.shops['a']
        seller = self.client_for(a['seller'])
        res = seller.post('/api/sales/', {
            'subtotal': '100', 'total': '100', 'cash_received': '100',
            'items': [{'product': a['product'].id, 'quantity': 1, 'unit_price': '100', 'total_price': '100'}],
        }, format='json')
        self.assertEqual(res.status_code, 201, res.content)
        sale = Sale.objects.get()
        self.assertEqual(sale.vendor, a['vendor'])
        # Moving it to another shop through an update is ignored
        admin = self.client_for(a['admin'])
        admin.patch(f'/api/sales/{sale.id}/', {'vendor': self.shops['b']['vendor'].id}, format='json')
        sale.refresh_from_db()
        self.assertEqual(sale.vendor, a['vendor'])
        self.assertEqual(self.client_for(self.shops['b']['admin']).get('/api/sales/').data['count'], 0)

    def test_sku_unique_within_shop_only(self):
        admin = self.client_for(self.shops['a']['admin'])
        res = admin.post('/api/products/', {'name': 'Dup', 'sku': 'PAN-1', 'price': '1', 'cost_price': '1', 'stock': 0})
        self.assertEqual(res.status_code, 400)
        self.assertIn('sku', res.data['error']['field_errors'])

    def test_reports_cover_own_shop_only(self):
        a, b = self.shops['a'], self.shops['b']
        Expense.objects.create(vendor=b['vendor'], date='2026-12-01', amount=Decimal('999'))
        client = self.client_for(a['admin'])
        stats = client.get('/api/reports/dashboard/').data
        self.assertEqual((stats['total_products'], stats['total_sellers']), (1, 1))
        inventory = client.get('/api/reports/inventory/').data
        self.assertEqual(inventory['summary']['total_products'], 1)
        pnl = client.get('/api/reports/pnl/?start_date=2026-12-01&end_date=2026-12-31')
        self.assertEqual(pnl.status_code, 200)
        self.assertEqual(float(pnl.data['totals']['expenses']), 0)
        self.assertEqual(client.get('/api/expenses/').data['count'], 0)
        export = client.get('/api/reports/exports/products/').content.decode()
        self.assertIn('Pan a', export)
        self.assertNotIn('Pan b', export)

    def test_new_team_member_joins_admins_shop(self):
        a = self.shops['a']
        client = self.client_for(a['admin'])
        res = client.post('/api/users/', {
            'username': 'new', 'email': 'new@example.com', 'password': PASSWORD, 'role': 'seller',
        }, format='json')
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual(User.objects.get(email='new@example.com').vendor, a['vendor'])
        res = client.post('/api/users/', {
            'username': 'boss', 'email': 'boss@example.com', 'password': PASSWORD, 'role': 'superadmin',
        }, format='json')
        self.assertEqual(res.status_code, 400)


class PrivilegeTests(ShopFixture):
    def test_seller_cannot_promote_themselves(self):
        seller = self.shops['a']['seller']
        client = self.client_for(seller)
        client.put('/api/users/update_profile/', {'role': 'admin', 'first_name': 'Sam'}, format='json')
        self.assertEqual(client.patch(f'/api/users/{seller.id}/', {'role': 'admin'}, format='json').status_code, 403)
        seller.refresh_from_db()
        self.assertEqual(seller.role, 'seller')
        self.assertEqual(seller.first_name, 'Sam')

    def test_platform_admin_has_no_shop_data(self):
        client = self.client_for(self.platform)
        self.assertEqual(client.get('/api/products/').status_code, 403)
        self.assertEqual(client.get('/api/reports/dashboard/').status_code, 403)

    def test_shop_admin_cannot_manage_vendors(self):
        client = self.client_for(self.shops['a']['admin'])
        self.assertEqual(client.get('/api/vendors/').status_code, 403)


class PlatformTests(ShopFixture):
    def test_create_shop_with_owner(self):
        client = self.client_for(self.platform)
        res = client.post('/api/vendors/', {
            'name': 'Mama Pots', 'phone': '0700000000',
            'owner_first_name': 'Asha', 'owner_email': 'Asha@Example.com', 'owner_password': PASSWORD,
        }, format='json')
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual(res.data['owner']['email'], 'asha@example.com')
        owner = User.objects.get(email='asha@example.com')
        self.assertEqual((owner.role, owner.vendor.name), ('admin', 'Mama Pots'))
        # The new owner starts with an empty shop
        self.assertEqual(self.client_for(owner).get('/api/products/').data['count'], 0)

    def test_list_has_stats(self):
        res = self.client_for(self.platform).get('/api/vendors/')
        row = next(r for r in res.data['results'] if r['id'] == self.shops['a']['vendor'].id)
        self.assertEqual((row['members_count'], row['products_count']), (2, 1))
        summary = self.client_for(self.platform).get('/api/vendors/summary/').data
        self.assertEqual((summary['vendors'], summary['members']), (2, 4))

    def test_platform_admin_sees_every_user(self):
        platform = self.client_for(self.platform)
        a = self.shops['a']

        def emails(**params):
            res = platform.get('/api/vendors/users/', params)
            self.assertEqual(res.status_code, 200, res.content)
            return sorted(r['email'] for r in res.data['results'])

        self.assertEqual(emails(), ['admin-a@example.com', 'admin-b@example.com', 'root@example.com', 'seller-a@example.com', 'seller-b@example.com'])
        self.assertEqual(emails(role='seller'), ['seller-a@example.com', 'seller-b@example.com'])
        self.assertEqual(emails(search='shop b admin'), ['admin-b@example.com'])
        a['seller'].is_active = False
        a['seller'].save()
        self.assertEqual(emails(is_active='false'), ['seller-a@example.com'])
        row = platform.get('/api/vendors/users/', {'search': 'seller-a'}).data['results'][0]
        self.assertEqual(row['vendor'], {'id': a['vendor'].id, 'name': 'Shop A', 'is_active': True})
        self.assertNotIn('salary', row)
        self.assertEqual(self.client_for(a['admin']).get('/api/vendors/users/').status_code, 403)

    def test_platform_admin_opens_a_user(self):
        a = self.shops['a']
        Sale.objects.create(vendor=a['vendor'], seller=a['seller'], subtotal=100, total=100, status='completed', customer_name='Private Person')
        platform = self.client_for(self.platform)
        res = platform.get(f"/api/vendors/users/{a['seller'].id}/")
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual((res.data['vendor']['name'], res.data['two_factor']), ('Shop A', False))
        sales = res.data['sales']
        self.assertEqual((sales['totals']['sales_count'], sales['totals']['revenue'], len(sales['recent']), len(sales['trend'])), (1, 100, 1, 30))
        self.assertNotIn('gross_profit', sales['totals'])
        self.assertNotIn('Private Person', res.content.decode())
        self.assertIsNone(platform.get(f'/api/vendors/users/{self.platform.id}/').data['sales'])
        self.assertEqual(platform.get('/api/vendors/users/999999/').status_code, 404)
        shop_admin = self.client_for(a['admin'])
        self.assertEqual(shop_admin.get(f"/api/vendors/users/{a['seller'].id}/").status_code, 403)
        # The shop's own page about them still has everything
        own = shop_admin.get(f"/api/users/{a['seller'].id}/insights/").data
        self.assertEqual((own['totals']['revenue'], own['recent_sales'][0]['customer']), (100, 'Private Person'))
        self.assertIn('gross_profit', own['totals'])

    def test_platform_admin_edits_a_users_details(self):
        platform = self.client_for(self.platform)
        a, seller = self.shops['a'], self.shops['a']['seller']
        url = f"/api/vendors/{a['vendor'].id}/members/{seller.id}/"
        with mock.patch('apps.vendors.views.notify') as notify:
            res = platform.put(url, {'first_name': ' Asha ', 'phone': '0712'}, format='json')
            self.assertEqual(res.status_code, 200, res.content)
            notify.assert_not_called()
            res = platform.put(url, {'email': 'Asha@Example.com'}, format='json')
            self.assertEqual(res.status_code, 200, res.content)
            notify.assert_called_once()
        seller.refresh_from_db()
        self.assertEqual((seller.first_name, seller.phone, seller.email, seller.role, seller.is_active), ('Asha', '0712', 'asha@example.com', 'seller', True))
        self.client_for(seller)  # signs in with the new email
        for bad in ({'email': 'ADMIN-b@example.com'}, {'email': 'nope'}, {'first_name': ''}, {'phone': '1' * 30}):
            self.assertEqual(platform.put(url, bad, format='json').status_code, 400, bad)
        # An account from before today's roles can be edited, and given one of them
        User.objects.filter(pk=seller.pk).update(role='customer')
        self.assertEqual(platform.put(url, {'phone': '0713'}, format='json').status_code, 200)
        self.assertEqual(platform.put(url, {'role': 'customer'}, format='json').status_code, 400)
        self.assertEqual(platform.put(url, {'role': 'seller'}, format='json').data['role'], 'seller')
        # Not through another shop, and not by a shop's own admin
        self.assertEqual(platform.put(f"/api/vendors/{self.shops['b']['vendor'].id}/members/{seller.id}/", {'phone': '1'}, format='json').status_code, 404)
        self.assertEqual(self.client_for(a['admin']).put(url, {'phone': '1'}, format='json').status_code, 403)

    def test_suspending_a_shop_locks_out_its_team(self):
        a = self.shops['a']
        client = self.client_for(a['seller'])  # token issued before suspension
        res = self.client_for(self.platform).patch(f"/api/vendors/{a['vendor'].id}/", {'is_active': False}, format='json')
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(client.get('/api/products/').status_code, 401)
        res = APIClient().post('/api/auth/login/', {'email': a['seller'].email, 'password': PASSWORD}, format='json')
        self.assertEqual(res.status_code, 401)
        # Other shops are unaffected
        self.assertEqual(self.client_for(self.shops['b']['seller']).get('/api/products/').status_code, 200)

    def test_reactivating_a_shop_lets_its_team_back_in(self):
        a = self.shops['a']
        client = self.client_for(a['seller'])  # token issued before suspension
        platform = self.client_for(self.platform)
        url = f"/api/vendors/{a['vendor'].id}/"
        login = {'email': a['seller'].email, 'password': PASSWORD}
        self.assertEqual(platform.patch(url, {'is_active': False}, format='json').status_code, 200)
        self.assertEqual(client.get('/api/products/').status_code, 401)

        res = platform.patch(url, {'is_active': True}, format='json')
        self.assertEqual(res.status_code, 200, res.content)
        self.assertTrue(res.data['is_active'])
        # The old session works again, and so does a new sign-in; the shop's data is still there
        res = client.get('/api/products/')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(len(res.data['results']), 1)
        res = APIClient().post('/api/auth/login/', login, format='json')
        self.assertEqual(res.status_code, 200, res.content)

    def test_shop_admin_edits_own_shop(self):
        admin = self.client_for(self.shops['a']['admin'])
        res = admin.patch('/api/vendors/current/', {'name': 'Shop A Ltd', 'is_active': False}, format='json')
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual((res.data['name'], res.data['is_active']), ('Shop A Ltd', True))
        seller = self.client_for(self.shops['a']['seller'])
        self.assertEqual(seller.get('/api/vendors/current/').data['name'], 'Shop A Ltd')
        self.assertEqual(seller.patch('/api/vendors/current/', {'name': 'x'}, format='json').status_code, 403)


class ShopCurrencyTests(ShopFixture):
    def test_admin_picks_the_currency_for_the_whole_shop(self):
        ExchangeRate.objects.create(currency='USD', rate=Decimal('2777.83'), buying=Decimal('2764.01'), source='exchangerate-api')
        admin = self.client_for(self.shops['a']['admin'])
        # The rate can't be set by hand
        res = admin.put('/api/vendors/current/', {'currency': 'USD', 'usd_rate': '1'}, format='json')
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual((res.data['currency'], res.data['usd_rate'], res.data['usd_cash_rate'], res.data['usd_rate_source']),
                         ('USD', Decimal('2777.83'), Decimal('2764.01'), 'exchangerate-api'))
        login = APIClient().post(
            '/api/auth/login/', {'email': self.shops['a']['seller'].email, 'password': PASSWORD}, format='json')
        shop = login.data['user']['vendor']
        self.assertEqual((shop['currency'], shop['usd_rate'], shop['usd_cash_rate']), ('USD', '2777.83', '2764.01'))
        seller = self.client_for(self.shops['a']['seller'])
        self.assertEqual(seller.get('/api/users/me/').data['vendor']['currency'], 'USD')
        self.assertEqual(seller.put('/api/vendors/current/', {'currency': 'TZS'}, format='json').status_code, 403)
        self.shops['b']['vendor'].refresh_from_db()
        self.assertEqual(self.shops['b']['vendor'].currency, 'TZS')
        self.assertEqual(admin.put('/api/vendors/current/', {'currency': 'EUR'}, format='json').status_code, 400)


class ReportFileCurrencyTests(TestCase):
    """Downloaded reports are in the shop's currency."""

    def setUp(self):
        D = Decimal
        self.shop = Vendor.objects.create(name='Shop A')
        ExchangeRate.objects.create(currency='USD', rate=D('2513'), buying=D('2500'))
        admin = User.objects.create_user(username='adm', email='adm@example.com', password='x', vendor=self.shop, role='admin')
        Product.objects.create(vendor=self.shop, name='Shoe', sku='S1', price=D('5000'), cost_price=D('2500'), stock=4)
        Expense.objects.create(vendor=self.shop, date=timezone.localdate(), category='other', description='Rent', amount=D('10000'))
        self.client = APIClient()
        self.client.force_authenticate(admin)

    def files(self):
        import io
        from openpyxl import load_workbook
        res = self.client.get('/api/reports/pnl/', {'export': 'xlsx'})
        rows = [r for r in load_workbook(io.BytesIO(res.content)).worksheets[0].iter_rows(values_only=True)]
        expenses = next(r[1] for r in rows if r[0] == 'Total expenses')
        csvs = [self.client.get(url).content.decode() for url in
                ('/api/reports/exports/products/', '/api/reports/exports/sales/')]
        return rows[2][0], expenses, csvs

    def test_shillings_then_dollars(self):
        title, expenses, csvs = self.files()
        self.assertIn('(TZS)', title)
        self.assertEqual(expenses, -10000)
        self.assertIn('20000.00', csvs[0])
        self.shop.currency = 'USD'
        self.shop.save()
        title, expenses, csvs = self.files()
        self.assertIn('(USD)', title)
        self.assertEqual(expenses, -4)
        self.assertIn('8.00', csvs[0])
        self.assertIn('Price (USD)', csvs[0])
        for text in csvs:
            self.assertNotIn('TZS', text)


class ExchangeRateTests(TestCase):
    """The rate looks after itself, whatever the sources do."""
    MAIN, BACKUP = 'exchangerate-api', 'currency-api'

    def refresh(self, main=None, backup=None, force=True):
        """refresh() with sources that quote these middle rates; None can't be reached."""
        def source(middle):
            if middle is None:
                return mock.Mock(side_effect=OSError('no internet'))
            return mock.Mock(return_value=exchange.Quote(Decimal(middle), Decimal(middle) - 10, timezone.now()))
        self.sources = {self.MAIN: source(main), self.BACKUP: source(backup)}
        logging.disable(logging.WARNING)
        self.addCleanup(logging.disable, logging.NOTSET)
        with mock.patch.dict(exchange.SOURCES, self.sources):
            exchange.refresh(force=force)
        found = exchange.saved_rate()
        return (found.rate, found.source) if found else None

    def test_reads_both_apis(self):
        answers = {
            exchange._exchangerate_api: '{"time_last_update_unix": 1797984151, "rates": {"TZS": 2773.963819}}',
            exchange._currency_api: '{"date": "2026-12-23", "usd": {"tzs": 2773.963819}}',
        }
        for read, answer in answers.items():
            with mock.patch.object(exchange, '_get', return_value=answer):
                quote = read()
            self.assertEqual(quote.middle, Decimal('2773.963819'))
            self.assertEqual(quote.buying.quantize(Decimal('0.01')), Decimal('2760.09'))
            self.assertEqual(quote.published.date().isoformat(), '2026-12-23')

    def test_main_source_first_and_not_looked_up_again_until_due(self):
        self.assertEqual(self.refresh(main='2773.96', backup='2700'), (Decimal('2773.96'), self.MAIN))
        self.sources[self.BACKUP].assert_not_called()
        self.assertEqual(self.refresh(main='2800', force=False), (Decimal('2773.96'), self.MAIN))
        self.sources[self.MAIN].assert_not_called()
        ExchangeRate.objects.update(next_check=timezone.now())
        self.assertEqual(self.refresh(main='2800', force=False), (Decimal('2800'), self.MAIN))

    def test_backup_steps_in(self):
        self.assertEqual(self.refresh(backup='2773.79'), (Decimal('2773.79'), self.BACKUP))

    def test_keeps_the_last_rate_when_nothing_answers(self):
        self.assertIsNone(self.refresh())
        self.refresh(main='2773.96')
        self.assertEqual(self.refresh(), (Decimal('2773.96'), self.MAIN))

    def test_nonsense_is_ignored(self):
        self.refresh(main='2773.96')
        self.assertEqual(self.refresh(main='27.7'), (Decimal('2773.96'), self.MAIN))

    @override_settings(EXCHANGE_RATE_LOOKUP=True)
    def test_pages_never_wait_for_a_lookup(self):
        with mock.patch.object(exchange, '_refresh_in_background') as background:
            self.assertIsNone(exchange.current_rate())
            self.assertEqual(background.call_count, 1)
            self.refresh(main='2773.96')
            self.assertEqual(exchange.current_rate().rate, Decimal('2773.96'))
            self.assertEqual(background.call_count, 1)
            ExchangeRate.objects.update(next_check=timezone.now())
            exchange.current_rate()
            self.assertEqual(background.call_count, 2)


class ShopLogoTests(ShopFixture):
    """A shop administrator uploads the shop's logo; everyone in the shop gets it with their login."""

    def setUp(self):
        super().setUp()
        import shutil, tempfile
        from django.test import override_settings
        media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        override = override_settings(MEDIA_ROOT=media)
        override.enable()
        self.addCleanup(override.disable)

    @staticmethod
    def png(name='logo.png'):
        import io
        from PIL import Image
        from django.core.files.uploadedfile import SimpleUploadedFile
        buf = io.BytesIO()
        Image.new('RGB', (8, 8), 'red').save(buf, 'PNG')
        return SimpleUploadedFile(name, buf.getvalue(), content_type='image/png')

    def test_upload_show_at_login_and_remove(self):
        a = self.shops['a']
        admin = self.client_for(a['admin'])
        res = admin.put('/api/vendors/current/', {'logo': self.png()}, format='multipart')
        self.assertEqual(res.status_code, 200, res.content)
        self.assertIn('shop-logos/', res.data['logo'])
        # The seller sees it at login, the other shop doesn't
        login = APIClient().post('/api/auth/login/', {'email': a['seller'].email, 'password': PASSWORD}, format='json')
        self.assertIn('shop-logos/', login.data['user']['vendor']['logo'])
        other = APIClient().post('/api/auth/login/', {'email': self.shops['b']['seller'].email, 'password': PASSWORD}, format='json')
        self.assertIsNone(other.data['user']['vendor']['logo'])
        # Removing it clears it and deletes the file
        path = Vendor.objects.get(pk=a['vendor'].pk).logo.path
        res = admin.patch('/api/vendors/current/', {'logo': None}, format='json')
        self.assertEqual(res.status_code, 200, res.content)
        self.assertIsNone(res.data['logo'])
        import os
        self.assertFalse(os.path.exists(path))

    def test_only_admins_and_only_images(self):
        a = self.shops['a']
        seller = self.client_for(a['seller'])
        self.assertEqual(seller.put('/api/vendors/current/', {'logo': self.png()}, format='multipart').status_code, 403)
        from django.core.files.uploadedfile import SimpleUploadedFile
        bad = SimpleUploadedFile('logo.png', b'not an image', content_type='image/png')
        admin = self.client_for(a['admin'])
        self.assertEqual(admin.put('/api/vendors/current/', {'logo': bad}, format='multipart').status_code, 400)


class SignupTests(TestCase):
    def setUp(self):
        from django.core.cache import cache
        cache.clear()  # throttle counters

    def payload(self, **extra):
        return {
            'name': 'Jikoni Bora', 'phone': '0711000000',
            'owner_first_name': 'Neema', 'owner_last_name': 'K',
            'owner_email': 'neema@example.com', 'owner_password': PASSWORD, **extra,
        }

    def test_signup_creates_active_shop_and_signs_in(self):
        res = APIClient().post('/api/auth/signup/', self.payload(), format='json')
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual(res.data['user']['role'], 'admin')
        self.assertEqual(res.data['user']['vendor']['name'], 'Jikoni Bora')
        vendor = Vendor.objects.get(name='Jikoni Bora')
        self.assertTrue(vendor.is_active)
        self.assertEqual(vendor.email, 'neema@example.com')
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {res.data['access']}")
        self.assertEqual(client.get('/api/products/').data['count'], 0)

    def test_signup_cannot_set_privileged_fields(self):
        res = APIClient().post('/api/auth/signup/', self.payload(notes='x', is_active=False, role='superadmin'), format='json')
        self.assertEqual(res.status_code, 201, res.content)
        owner = User.objects.get(email='neema@example.com')
        self.assertEqual((owner.role, owner.vendor.is_active, owner.vendor.notes), ('admin', True, ''))

    def test_signup_rejects_taken_email_and_weak_password(self):
        make_user(Vendor.objects.create(name='Old'), 'admin', 'neema@example.com')
        res = APIClient().post('/api/auth/signup/', self.payload(owner_password='123'), format='json')
        self.assertEqual(res.status_code, 400)
        errors = res.data['error']['field_errors']
        self.assertIn('owner_email', errors)
        self.assertIn('owner_password', errors)
        self.assertEqual(Vendor.objects.count(), 1)

    def test_signup_is_rate_limited(self):
        client = APIClient()
        codes = [
            client.post('/api/auth/signup/', self.payload(owner_email=f'n{i}@example.com', name=f'Shop {i}'), format='json').status_code
            for i in range(11)
        ]
        self.assertEqual(codes[:10], [201] * 10)
        self.assertEqual(codes[10], 429)
