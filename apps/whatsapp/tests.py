import re
from datetime import date, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.core import mail
from django.core.cache import cache
from django.test import SimpleTestCase, override_settings
from django.utils import timezone

from apps.products.models import Product
from apps.sales.models import Sale, SaleItem
from apps.vendors.models import Vendor
from apps.vendors.tests import ShopFixture

from . import credits, kliqo
from .models import Message, Recipient
from .reports import due, period, period_text, send_due, update_statuses, values
from .templates import EXAMPLES, FOOTER, TEMPLATES, fill, variables

SUNDAY = date(2026, 12, 27)


def at(day, hour):
    return timezone.make_aware(datetime(day.year, day.month, day.day, hour))


class TemplateTests(SimpleTestCase):
    def test_templates_follow_whatsapps_rules(self):
        for key, (title, body, button, _) in TEMPLATES.items():
            self.assertEqual(len(EXAMPLES[key]), variables(body), key)
            self.assertFalse(body.startswith('{{') or body.endswith('}}'), key)
            self.assertLess(len(title), 60)
            self.assertLess(len(FOOTER[key[1]]), 60)
            self.assertLessEqual(len(button), 25)

    def test_periods(self):
        self.assertEqual(period('daily', SUNDAY), SUNDAY)
        self.assertEqual(period('weekly', SUNDAY), date(2026, 12, 21))
        self.assertIsNone(period('weekly', date(2026, 12, 26)))
        self.assertEqual(period('monthly', date(2026, 12, 31)), date(2026, 12, 1))
        self.assertIsNone(period('monthly', SUNDAY))
        self.assertEqual(period_text(date(2026, 12, 21), SUNDAY, 'en'), '21 to 27 December 2026')
        self.assertEqual(period_text(date(2026, 12, 28), date(2027, 1, 3), 'sw'), '28 Desemba 2026 hadi 3 Januari 2027')

    def test_hours(self):
        self.assertEqual(due(at(SUNDAY, 21)), ('evening', SUNDAY))
        self.assertEqual(due(at(SUNDAY, 7)), ('morning', SUNDAY - timedelta(days=1)))
        self.assertIsNone(due(at(SUNDAY, 6)))
        self.assertIsNone(due(at(SUNDAY, 14)))


@override_settings(KLIQO_API_KEY='k', KLIQO_PHONE_NUMBER_ID='123')
class WhatsAppTests(ShopFixture):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.shop, self.other = self.shops['a']['vendor'], self.shops['b']['vendor']
        Vendor.objects.update(whatsapp_credits=1000, subscription='free')
        prices = patch('apps.whatsapp.credits._read', return_value={'packs': [], 'cost': 5})
        self.prices = prices.start()
        self.addCleanup(prices.stop)
        self.admin = self.client_for(self.shops['a']['admin'])
        self.calls = []
        patcher = patch('apps.whatsapp.kliqo.call', side_effect=self.answer)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.refuse = None

    def answer(self, method, path, body=None, key=''):
        self.calls.append((path, body, key))
        if self.refuse:
            raise kliqo.KliqoError(self.refuse)
        if path == '/otp':
            return {'id': 'ver_1'}
        if path.endswith('/check'):
            if body['code'] != '654321':
                raise kliqo.KliqoError('INVALID_CODE')
            return {'verified': True}
        if method == 'GET':
            return {'status': 'failed', 'error': {'code': 'INVALID_RECIPIENT'}}
        return {'id': len(self.calls)}

    def recipient(self, vendor=None, **extra):
        return Recipient.objects.create(**{
            'vendor': vendor or self.shop, 'name': 'Asha', 'phone': '255712345678', 'verified_at': timezone.now(), **extra})

    def sale(self, day, quantity=2):
        product = self.shops['a']['product']
        total = Decimal(100 * quantity)
        sale = Sale.objects.create(vendor=self.shop, seller=self.shops['a']['admin'], subtotal=total, total=total,
                                   status='completed', payment_method='cash', receipt_number=f'R{day}{quantity}')
        SaleItem.objects.create(sale=sale, product=product, quantity=quantity, unit_price=100, total_price=total, unit_cost=60)
        Sale.objects.filter(pk=sale.pk).update(created_at=at(day, 10))

    def balance(self):
        return Vendor.objects.get(pk=self.shop.pk).whatsapp_credits

    def sent(self):
        return [body['template']['name'] for path, body, _ in self.calls if path == '/messages']

    def add(self, phone='0712 345 678', **extra):
        return self.admin.post('/api/whatsapp/recipients/', {'name': 'Asha', 'phone': phone, **extra}, format='json')

    def test_a_number_is_added_once_its_owner_types_the_code(self):
        res = self.add()
        self.assertEqual((res.status_code, res.data['phone']), (201, '255712345678'))
        self.assertEqual(self.admin.get('/api/whatsapp/').data['recipients'], [])
        url = f"/api/whatsapp/recipients/{res.data['id']}/"
        self.assertEqual(self.admin.post(url + 'confirm/', {'code': '111111'}, format='json').status_code, 400)
        self.assertEqual(self.admin.post(url + 'test/').status_code, 404)
        self.assertEqual(self.admin.post(url + 'confirm/', {'code': '654 321'}, format='json').status_code, 200)
        self.assertEqual(len(self.admin.get('/api/whatsapp/').data['recipients']), 1)
        self.assertEqual(self.add().status_code, 400)
        # The confirmed phone can't be swapped for another
        self.admin.put(url, {'phone': '0755000000', 'sales': 'weekly'}, format='json')
        kept = Recipient.objects.get()
        self.assertEqual((kept.phone, kept.sales), ('255712345678', 'weekly'))

    def test_only_tanzanian_mobiles_and_only_three(self):
        for wrong in ('12345', '+44 7700 900123', '022 211 1111'):
            self.assertEqual(self.add(wrong).status_code, 400, wrong)
        self.assertEqual(self.calls, [])
        for i in range(3):
            self.recipient(phone=f'25571234567{i}')
        self.assertEqual(self.add('0755 000 000').status_code, 400)

    def test_shops_and_sellers_are_kept_out(self):
        theirs = self.recipient(self.other)
        for method, url in (('put', ''), ('delete', ''), ('post', 'test/'), ('post', 'confirm/')):
            res = getattr(self.admin, method)(f'/api/whatsapp/recipients/{theirs.pk}/{url}', {}, format='json')
            self.assertEqual(res.status_code, 404, (method, url))
        seller = self.client_for(self.shops['a']['seller'])
        self.assertEqual(seller.get('/api/whatsapp/').status_code, 403)
        self.assertEqual(self.admin.post(f'/api/whatsapp/shops/{self.shop.pk}/', {}, format='json').status_code, 403)

    def test_nothing_is_sent_without_credits(self):
        self.recipient(low_stock='off', best_sellers='off')
        Vendor.objects.filter(pk=self.shop.pk).update(whatsapp_credits=4)
        self.assertEqual(self.add('0755 000 000').status_code, 403)
        self.assertEqual(self.admin.post(f'/api/whatsapp/recipients/{Recipient.objects.get().pk}/test/').status_code, 403)
        self.assertEqual(send_due(at(timezone.localdate(), 21)), 0)
        self.assertEqual(self.calls, [])

    def test_each_report_goes_once_on_its_day(self):
        self.sale(SUNDAY)
        Product.objects.filter(vendor=self.shop).update(stock=1)
        self.recipient()
        self.recipient(phone='255755000000', send_at='morning')
        send_due(at(SUNDAY - timedelta(days=1), 21))
        self.assertEqual(self.sent(), ['shop_sales_en'])
        self.calls.clear()
        for hour in (21, 22, 23):
            send_due(at(SUNDAY, hour))
        self.assertEqual(self.sent(), ['shop_sales_en', 'shop_best_sellers_en', 'shop_low_stock_en'])
        self.calls.clear()
        send_due(at(SUNDAY + timedelta(days=1), 7))
        self.assertEqual(self.calls[0][1]['to'], '255755000000')
        self.assertEqual(len(self.calls), 3)

    def test_what_the_reports_say(self):
        self.sale(SUNDAY)
        self.sale(SUNDAY - timedelta(days=3), quantity=3)
        Product.objects.filter(vendor=self.shop).update(name='Pan\n   big', stock=0)
        week = (self.shop, SUNDAY - timedelta(days=6), SUNDAY)
        self.assertEqual(values('sales', *week, 'en'),
                         ['Shop A', '21 to 27 December 2026', 'TSh 500', '2', 'TSh 300', 'TSh 0', 'TSh 200'])
        self.assertEqual(values('best_sellers', *week, 'en')[2], '1. Pan big, 5 sold')
        self.assertEqual(values('low_stock', *week, 'sw')[1:], ['27 Desemba 2026', '1', 'Pan big (zimeisha)'])
        self.assertIsNone(values('best_sellers', self.other, *week[1:], 'en'))
        for report in ('sales', 'best_sellers', 'low_stock'):
            for value in values(report, *week, 'en'):
                self.assertIsNone(re.search(r'[\n\t]| {4}', value))

    def test_long_lists_stay_within_whatsapps_limit(self):
        Product.objects.bulk_create([
            Product(vendor=self.shop, name=f'{i} ' + 'long name ' * 20, sku=f'L{i}', price=1, cost_price=1, stock=0) for i in range(30)])
        for language in ('en', 'sw'):
            content = values('low_stock', self.shop, SUNDAY, SUNDAY, language)
            self.assertLess(len(fill(TEMPLATES['low_stock', language][1], content)), 1024)
        self.assertTrue(content[3].endswith('na nyingine 22'))

    def test_a_failure_is_tried_again_with_the_same_key(self):
        self.recipient(low_stock='off', best_sellers='off')
        self.refuse = 'UNREACHABLE'
        self.assertEqual(send_due(at(SUNDAY, 21)), 0)
        self.refuse = None
        self.assertEqual(send_due(at(SUNDAY, 22)), 1)
        self.assertEqual(len({key for *_, key in self.calls}), 1)
        self.assertEqual(self.balance(), 995)
        self.assertEqual(Message.objects.get().status, 'accepted')

    def test_a_dead_number_shows(self):
        to = self.recipient(low_stock='off', best_sellers='off')
        send_due(at(SUNDAY, 21))
        update_statuses()
        self.assertEqual(self.admin.get('/api/whatsapp/').data['recipients'][0]['last_message']['status'], 'failed')
        self.assertEqual(to.messages.get().error, 'INVALID_RECIPIENT')
        self.assertEqual(self.balance(), 1000)  # given back
        self.calls.clear()
        send_due(at(SUNDAY, 22))
        self.assertEqual(self.sent(), [])

    def test_three_tests_a_day(self):
        url = f'/api/whatsapp/recipients/{self.recipient(language="sw").pk}/test/'
        self.assertEqual([self.admin.post(url).status_code for _ in range(4)], [200, 200, 200, 400])
        self.assertEqual(self.sent(), ['shop_sales_sw'] * 3)

    def test_reports_wait_for_credits_and_admins_hear_once(self):
        self.sale(SUNDAY)
        Vendor.objects.filter(pk=self.shop.pk).update(whatsapp_credits=52)
        self.recipient(low_stock='off')
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(send_due(at(SUNDAY, 21)), 2)
        self.assertEqual((self.balance(), [m.to for m in mail.outbox]), (42, [['admin-a@example.com']]))
        Vendor.objects.filter(pk=self.shop.pk).update(whatsapp_credits=5)
        week = SUNDAY + timedelta(days=7)
        self.sale(week)
        self.assertEqual(send_due(at(week, 21)), 1)
        credits.add(self.shop, 10)
        self.assertEqual(send_due(at(week, 22)), 1)
        self.assertEqual(self.balance(), 5)

    def test_platform_admins_add_and_take_back_credits(self):
        platform, url = self.client_for(self.platform), f'/api/whatsapp/shops/{self.shop.pk}/'
        res = platform.post(url, {'credits': 500, 'note': 'To try it'}, format='json')
        self.assertEqual((res.data['credits'], res.data['entries'][0]['note']), (1500, 'To try it'))
        self.assertEqual(platform.post(url, {'credits': -1501}, format='json').status_code, 400)
        self.assertEqual(platform.post(url, {'credits': 0}, format='json').status_code, 400)
        self.assertEqual(platform.post(url, {'credits': -1500}, format='json').data['credits'], 0)

    def test_platform_admins_see_the_kliqo_account(self):
        platform = self.client_for(self.platform)
        with patch('apps.whatsapp.kliqo.call', return_value={'whatsapp': {'credits': 9000}}):
            res = platform.get('/api/whatsapp/platform/')
        self.assertEqual((res.data['balance'], res.data['owned_by_shops']), (9000, 2000))
        self.refuse = 'UNREACHABLE'
        with self.assertLogs('apps.whatsapp.kliqo', 'ERROR'):
            self.assertIsNone(platform.get('/api/whatsapp/platform/').data['balance'])
        self.assertEqual(self.admin.get('/api/whatsapp/platform/').status_code, 403)

    def test_the_last_prices_stay_when_kliqo_is_away(self):
        self.prices.return_value = {'packs': [{'code': 'x'}], 'cost': 7}
        self.assertEqual(self.admin.get('/api/whatsapp/').data['cost'], 7)
        cache.delete('kliqo-prices-fresh')
        self.prices.side_effect = OSError
        self.assertEqual(credits.prices()['cost'], 7)
        cache.clear()
        self.assertEqual(credits.prices(), {'packs': [], 'cost': 5})

    @override_settings(KLIQO_API_KEY='', DEBUG=False)
    def test_without_kliqo_it_says_so(self):
        self.assertFalse(self.admin.get('/api/whatsapp/').data['available'])
        self.assertEqual(self.add().status_code, 503)
