from datetime import timedelta
from unittest.mock import patch

from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.vendors.models import Plan, Vendor
from apps.vendors.subscription import record_payment
from apps.vendors.tests import ShopFixture

from . import senjaro
from .models import OnlinePayment
from .service import refresh_open

PACKS = {'packs': [{'code': 'go', 'name': 'Go', 'price': '10000', 'credits': 3000}], 'cost': 5}
CARD = {'email': 'a@example.com', 'country': 'Tanzania', 'city': 'Dar es Salaam', 'address': 'Kariakoo'}


@override_settings(SENJARO_PUBLIC_KEY='k', SENJARO_SECRET_KEY='s', DEBUG=False)
class PaymentTests(ShopFixture):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.shop = self.shops['a']['vendor']
        self.ends = timezone.localdate() + timedelta(days=3)
        Vendor.objects.update(subscription='trial', subscription_ends_on=self.ends)
        Plan.objects.update_or_create(pk=1, defaults={'monthly_price': 35000, 'yearly_price': 400000})
        self.calls, self.word, self.amount, self.fail = [], 'PENDING', None, None
        for target, kwargs in (
            ('apps.payments.senjaro.call', {'side_effect': self.senjaro}),
            ('apps.whatsapp.credits.prices', {'return_value': PACKS}),
            ('apps.whatsapp.kliqo.available', {'return_value': True}),
        ):
            p = patch(target, **kwargs)
            p.start()
            self.addCleanup(p.stop)
        self.admin = self.client_for(self.shops['a']['admin'])

    def senjaro(self, path, body, key=''):
        self.calls.append((path, body, key))
        if self.fail:
            raise self.fail
        if path == 'payments/create':
            return {'status': 'success', 'data': {'reference': 'REF-1', 'status': 'pending'}}
        if path == 'card/pay':
            return {'status': 'success', 'data': {'reference': 'CARD-1', 'status': 'pending', 'checkout_url': 'https://pay.example.com/x'}}
        paid = self.amount or OnlinePayment.objects.first().amount
        if path == 'card/status':
            return {'status': 'success', 'data': {'reference': body['reference'], 'status': self.word, 'amount': {'currency': 'TZS', 'value': paid}}}
        return {'status': self.word, 'reference_id': body['referenceId'], 'amount': f'{paid}.00', 'currency': 'TZS'}

    def pay(self, client=None, **data):
        return (client or self.admin).post('/api/payments/', {'item': 'monthly', 'method': 'mobile', 'phone': '0712 345 678', **data}, format='json')

    def look(self, pk):
        OnlinePayment.objects.update(checked_at=None)
        return self.admin.get(f'/api/payments/{pk}/').data

    def ends_on(self):
        return Vendor.objects.get(pk=self.shop.pk).subscription_ends_on

    def test_mobile_money_renews_the_subscription_once(self):
        res = self.pay()
        self.assertEqual((res.status_code, res.data['status'], res.data['amount']), (201, 'pending', 35000))
        path, body, key = self.calls[0]
        self.assertEqual((path, body['phone_number'], body['details']), ('payments/create', '255712345678', {'amount': 35000, 'currency': 'TZS'}))
        self.assertEqual(key, res.data['id'])
        self.assertIn(res.data['id'], body['webhook_url'])
        self.assertEqual(self.look(res.data['id'])['status'], 'pending')
        self.assertEqual(self.ends_on(), self.ends)
        self.word = 'COMPLETED'
        self.assertEqual(self.look(res.data['id'])['status'], 'paid')
        self.look(res.data['id'])
        APIClient().post(f"/api/payments/{res.data['id']}/hook/")
        self.assertGreater(self.ends_on(), self.ends + timedelta(days=27))
        paid = self.shop.subscription_payments.get()
        self.assertEqual((paid.amount, paid.method, paid.reference), (35000, 'mobile', 'REF-1'))

    def test_a_card_buys_whatsapp_credits(self):
        self.assertEqual(self.pay(method='card', item='whatsapp', pack='go').status_code, 400)
        res = self.pay(method='card', item='whatsapp', pack='go', **CARD)
        self.assertEqual((res.data['amount'], res.data['checkout_url']), (10000, 'https://pay.example.com/x'))
        self.assertIsNone(OnlinePayment.objects.get().request)
        # The outer "success" of a waiting payment is not a paid one
        self.word = 'pending'
        self.assertEqual(self.look(res.data['id'])['status'], 'pending')
        self.word = 'success'
        self.assertEqual(self.admin.get('/api/payments/latest-card/').data['status'], 'pending')  # asked a moment ago
        self.assertEqual(self.look(res.data['id'])['status'], 'paid')
        self.assertEqual(Vendor.objects.get(pk=self.shop.pk).whatsapp_credits, 3000)

    def test_a_pack_added_to_a_subscription_is_one_payment(self):
        res = self.pay(pack='go')
        self.assertEqual((res.data['amount'], self.calls[0][1]['details']['amount']), (45000, 45000))
        self.word = 'COMPLETED'
        self.look(res.data['id'])
        self.look(res.data['id'])
        self.assertEqual(Vendor.objects.get(pk=self.shop.pk).whatsapp_credits, 3000)
        self.assertEqual(self.shop.subscription_payments.get().amount, 35000)

    def test_the_vat_inside_is_recorded(self):
        Plan.objects.update(vat_percent=15)
        self.pay()
        self.assertEqual((OnlinePayment.objects.get().amount, OnlinePayment.objects.get().vat), (35000, 4565))
        Plan.objects.update(vat_percent=0)
        self.pay(phone='0755 000 000')
        self.assertEqual(OnlinePayment.objects.first().vat, 0)

    def test_what_the_shop_sees_of_its_payments(self):
        pk = self.pay(pack='go').data['id']
        self.word = 'COMPLETED'
        row = self.admin.get(f'/api/payments/records/{pk}/').data  # looking brings it up to date
        self.assertEqual((row['status'], row['amount'], [x['amount'] for x in row['lines']]), ('paid', 45000, [35000, 10000]))
        self.assertEqual(row['covers']['starts_on'], self.ends + timedelta(days=1))
        by_hand = record_payment(self.shop, None, period='monthly', amount=30000, method='cash')
        rows = self.admin.get('/api/payments/records/').data
        self.assertEqual([r['id'] for r in rows], [f'r{by_hand.pk}', pk])  # the online one is there once
        self.assertEqual(self.admin.get(f'/api/payments/records/r{by_hand.pk}/').data['method'], 'cash')
        other = self.client_for(self.shops['b']['admin'])
        self.assertEqual(other.get('/api/payments/records/').data, [])
        for key in (pk, f'r{by_hand.pk}', 'r999999', 'r1x', 'nope'):
            self.assertEqual(other.get(f'/api/payments/records/{key}/').status_code, 404, key)
        self.assertEqual(self.client_for(self.shops['a']['seller']).get('/api/payments/records/').status_code, 403)

    def test_platform_admins_see_every_shops_payments(self):
        platform = self.client_for(self.platform)
        b = self.shops['b']['vendor']
        self.pay()
        self.word = 'COMPLETED'
        self.look(OnlinePayment.objects.get().pk)  # paid online: also a subscription payment, listed once
        old = OnlinePayment.objects.create(
            vendor=b, item='whatsapp', title='WhatsApp Go', amount=10000, method='mobile', phone='255755000111', status='failed')
        OnlinePayment.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=60))
        record_payment(b, self.platform, period='yearly', amount=400000, method='bank', reference='BANK-9')
        record_payment(b, self.platform, period='monthly', amount=1, method='cash', reference='MISTAKE')
        b.subscription_payments.filter(reference='MISTAKE').update(cancelled_at=timezone.now())

        def refs(**params):
            res = platform.get('/api/payments/all/', params)
            self.assertEqual(res.status_code, 200, res.content)
            return [(r['vendor']['id'], r['amount'], r['status']) for r in res.data['results']]

        online, bank, failed = (self.shop.pk, 35000, 'paid'), (b.pk, 400000, 'paid'), (b.pk, 10000, 'failed')
        self.assertEqual(refs(), [bank, online, failed])
        self.assertEqual(refs(status='paid'), [bank, online])
        self.assertEqual(refs(status='unpaid'), [failed])
        self.assertEqual(refs(status='pending'), [])
        self.assertEqual(refs(search='bank-9'), [bank])
        self.assertEqual(refs(search='0755 000 111'), [failed])
        self.assertEqual(refs(search=self.shop.name), [online])
        # The customer's name: who paid, or for a recorded payment the shop's administrator
        for key, first, last in (('a', 'Asha', 'Juma'), ('b', 'Neema', 'Said')):
            person = self.shops[key]['admin']
            person.first_name, person.last_name = first, last
            person.save()
        self.assertEqual(refs(search='asha'), [online])
        self.assertEqual(refs(search='Juma Asha'), [online])
        self.assertEqual(refs(search='neema said'), [bank])
        self.assertEqual(refs(search='asha said'), [])
        page = platform.get('/api/payments/all/', {'page_size': 2, 'page': 2}).data
        self.assertEqual((page['count'], len(page['results']), page['next']), (3, 1, None))
        # Only platform admins
        for who in ('admin', 'seller'):
            self.assertEqual(self.client_for(self.shops['a'][who]).get('/api/payments/all/').status_code, 403)
        self.assertEqual(APIClient().get('/api/payments/all/').status_code, 401)

    def test_platform_admins_open_one_payment(self):
        platform = self.client_for(self.platform)
        self.pay(pack='go')
        pk = OnlinePayment.objects.get().pk
        self.assertEqual(platform.get(f'/api/payments/all/{pk}/').data['status'], 'pending')
        self.word = 'COMPLETED'
        OnlinePayment.objects.update(checked_at=None)
        found = platform.get(f'/api/payments/all/{pk}/').data  # opening it asks Senjaro
        self.assertEqual((found['status'], found['vendor']['id'], found['undone']), ('paid', self.shop.pk, False))
        self.assertEqual([line['amount'] for line in found['lines']], [35000, 10000])
        self.assertIsNotNone(found['covers'])
        self.assertNotIn('checkout_url', found)
        self.shop.subscription_payments.update(cancelled_at=timezone.now())
        self.assertTrue(platform.get(f'/api/payments/all/{pk}/').data['undone'])
        record_payment(self.shop, self.platform, period='yearly', amount=400000, method='bank', reference='BANK-9')
        kept = self.shop.subscription_payments.get(reference='BANK-9')
        found = platform.get(f'/api/payments/all/r{kept.pk}/').data
        self.assertEqual((found['amount'], found['online'], found['reference']), (400000, False, 'BANK-9'))
        for key in ('nope', 'r999999', '9c9780ee-4cd7-47d7-ad4b-df9470ba4136'):
            self.assertEqual(platform.get(f'/api/payments/all/{key}/').status_code, 404)
        self.assertEqual(self.admin.get(f'/api/payments/all/{pk}/').status_code, 403)

    def test_the_chart_of_payments(self):
        platform = self.client_for(self.platform)
        now = timezone.now()
        for status, amount, days in (
            ('paid', 100, 0), ('failed', 20, 0), ('failed', 30, 40), ('cancelled', 1, 1), ('expired', 2, 1), ('pending', 5, 200),
        ):
            made = OnlinePayment.objects.create(
                vendor=self.shop, item='monthly', title='x', amount=amount, method='mobile', phone='255', status=status)
            at = now - timedelta(days=days)
            OnlinePayment.objects.filter(pk=made.pk).update(created_at=at, paid_at=at if status == 'paid' else None)
        record_payment(self.shop, self.platform, period='yearly', amount=400, method='bank', reference='')

        def trend(reach):
            data = platform.get('/api/payments/all/trend/', {'range': reach}).data
            for line, total in data['totals'].items():
                self.assertEqual(sum(p[line] for p in data['points']), total['count'])
            return data, {line: (t['count'], t['amount']) for line, t in data['totals'].items()}

        data, totals = trend('30d')
        self.assertEqual((data['grain'], len(data['points'])), ('daily', 30))
        self.assertEqual(data['points'][-1], {
            'period': timezone.localdate().isoformat(), 'paid': 2, 'pending': 0, 'failed': 1, 'cancelled': 0})
        self.assertEqual(totals, {'paid': (2, 500), 'pending': (0, 0), 'failed': (1, 20), 'cancelled': (2, 3)})
        data, totals = trend('90d')
        self.assertEqual((data['grain'], len(data['points']), totals['failed']), ('weekly', 13, (2, 50)))
        data, totals = trend('12m')
        self.assertEqual((data['grain'], len(data['points']), totals['pending']), ('monthly', 12, (1, 5)))
        self.assertEqual(self.admin.get('/api/payments/all/trend/').status_code, 403)

    def test_unpaid_attempts_leave_the_list(self):
        pk = self.pay().data['id']
        self.assertEqual(len(self.admin.get('/api/payments/records/').data), 1)
        OnlinePayment.objects.filter(pk=pk).update(created_at=timezone.now() - timedelta(days=8))
        self.assertEqual(self.admin.get('/api/payments/records/').data, [])

    def test_the_words_the_live_system_uses(self):
        pk = self.pay().data['id']
        self.word = 'SUCCESS'
        self.assertEqual(self.admin.get('/api/payments/settle/').data, {'paid': 1})
        self.assertEqual(self.admin.get('/api/payments/settle/').data, {'paid': 0})
        self.assertEqual(OnlinePayment.objects.get(pk=pk).status, 'paid')
        pk = self.pay(method='card', **CARD).data['id']
        self.word = 'failed'
        self.assertEqual(self.look(pk)['status'], 'failed')

    def test_a_bare_success_is_not_a_payment(self):
        pk = self.pay().data['id']
        with patch('apps.payments.senjaro.call', return_value={'status': 'success'}), self.assertLogs('apps.payments.senjaro', 'ERROR'):
            self.assertEqual(self.look(pk)['status'], 'pending')

    def test_a_notification_alone_proves_nothing(self):
        pk = self.pay().data['id']
        res = APIClient().post(f'/api/payments/{pk}/hook/', {'status': 'COMPLETED', 'amount': 35000}, format='json')
        self.assertEqual((res.status_code, OnlinePayment.objects.get().status), (200, 'pending'))
        self.assertEqual(self.ends_on(), self.ends)

    def test_too_little_money_is_not_paid(self):
        pk = self.pay().data['id']
        self.word, self.amount = 'COMPLETED', 100
        with self.assertLogs('apps.payments.senjaro', 'ERROR'):
            self.assertEqual(self.look(pk)['status'], 'pending')

    def test_failed_can_still_turn_out_paid(self):
        pk = self.pay().data['id']
        self.word = 'FAILED'
        self.assertEqual(self.look(pk)['status'], 'failed')
        self.word = 'COMPLETED'
        APIClient().post(f'/api/payments/{pk}/hook/')
        self.assertEqual(OnlinePayment.objects.get().status, 'paid')

    def test_a_phone_prompt_expires_after_an_hour_but_can_still_turn_out_paid(self):
        def aged(**age):
            OnlinePayment.objects.update(created_at=timezone.now() - timedelta(**age), checked_at=None)

        pk = self.pay().data['id']
        aged(minutes=50)
        self.assertEqual(self.look(pk)['status'], 'pending')
        aged(hours=2)
        self.fail = senjaro.Unclear('No answer')
        self.assertEqual(self.look(pk)['status'], 'pending')  # not closed on a guess
        self.fail = None
        self.assertEqual(self.look(pk)['status'], 'expired')
        self.assertEqual(self.ends_on(), self.ends)
        self.word = 'COMPLETED'  # paid late: they get what they bought, once
        self.assertEqual((refresh_open(), refresh_open()), (1, 0))
        self.assertGreater(self.ends_on(), self.ends + timedelta(days=27))
        self.assertEqual(self.shop.subscription_payments.count(), 1)

    def test_when_expired_payments_are_let_go(self):
        self.pay()
        OnlinePayment.objects.update(status='expired', created_at=timezone.now() - timedelta(days=3))
        self.calls.clear()
        refresh_open()
        self.assertEqual(self.calls, [])
        # A card's page stays open longer
        pk = self.pay(method='card', **CARD).data['id']
        OnlinePayment.objects.filter(pk=pk).update(created_at=timezone.now() - timedelta(hours=5))
        self.assertEqual(self.look(pk)['status'], 'pending')

    def test_no_answer_is_tried_again_with_the_same_key(self):
        self.fail = senjaro.Unclear('No answer')
        res = self.pay()
        self.assertEqual(res.data['status'], 'pending')
        self.fail = None
        self.look(res.data['id'])
        self.assertEqual(self.calls[0], self.calls[1])
        self.assertEqual(OnlinePayment.objects.get().reference, 'REF-1')
        # Never answered: given up, and the shop is told to ask before paying again
        OnlinePayment.objects.update(reference='', created_at=timezone.now() - timedelta(minutes=11))
        with self.assertLogs('apps.payments.service', 'ERROR'):
            self.assertIn('contact us', self.look(res.data['id'])['problem'])

    def test_refusals(self):
        self.fail = senjaro.Refused('400 bad phone')
        self.assertEqual(self.pay().status_code, 400)
        self.fail = senjaro.Refused('401 unauthorized')
        self.assertEqual(self.pay().status_code, 503)
        self.assertEqual(set(OnlinePayment.objects.values_list('status', flat=True)), {'failed'})

    def test_pressing_twice_is_one_payment(self):
        self.assertEqual(self.pay().data['id'], self.pay().data['id'])
        self.assertEqual(len(self.calls), 1)

    def test_who_can_pay_and_for_what(self):
        self.assertEqual(self.pay(self.client_for(self.shops['a']['seller'])).status_code, 403)
        self.assertEqual(self.pay(phone='12').status_code, 400)
        self.assertEqual(self.pay(item='whatsapp', pack='gone').status_code, 400)
        pk = self.pay().data['id']
        self.assertEqual(self.client_for(self.shops['b']['admin']).get(f'/api/payments/{pk}/').status_code, 404)
        Vendor.objects.update(subscription='free')
        self.assertEqual(self.pay(phone='0755 000 000').status_code, 400)
        with override_settings(SENJARO_SECRET_KEY=''):
            self.assertEqual(self.pay().status_code, 503)

    def test_what_is_known_is_filled_in(self):
        saved = lambda: self.admin.get('/api/payments/saved-details/').data
        self.assertEqual((saved()['phone'], saved()['address'], saved()['city']), ('', '', ''))
        Vendor.objects.filter(pk=self.shop.pk).update(phone='0755 000 000', address='Kariakoo\nIlala')
        self.assertEqual((saved()['phone'], saved()['address']), ('255755000000', 'Kariakoo, Ilala'))
        user = self.shops['a']['admin']
        user.phone = '0713 111 111'
        user.save()
        self.assertEqual(saved()['phone'], '255713111111')
        pk = self.pay(method='card', **{**CARD, 'address': 'Mikocheni'}).data['id']
        self.assertEqual(saved()['phone'], '255713111111')  # not paid yet
        self.word = 'success'
        self.look(pk)
        self.assertEqual((saved()['phone'], saved()['address'], saved()['city']), ('255712345678', 'Mikocheni', 'Dar es Salaam'))
        self.assertEqual(self.client_for(self.shops['b']['admin']).get('/api/payments/saved-details/').data['city'], '')

    def test_a_view_only_shop_can_pay(self):
        Vendor.objects.update(subscription_ends_on=self.ends - timedelta(days=90))
        pk = self.pay().data['id']
        self.word = 'COMPLETED'
        self.look(pk)
        self.assertGreaterEqual(self.ends_on(), timezone.localdate() + timedelta(days=27))

    def test_closed_pages_are_finished_by_the_job(self):
        self.pay()
        self.assertEqual(refresh_open(), 0)
        self.word = 'COMPLETED'
        self.assertEqual((refresh_open(), refresh_open()), (1, 0))
        self.pay(phone='0755 000 000')
        self.word = 'PENDING'
        OnlinePayment.objects.filter(status='pending').update(created_at=timezone.now() - timedelta(days=3))
        refresh_open()
        self.assertEqual(OnlinePayment.objects.filter(status='expired').count(), 1)
