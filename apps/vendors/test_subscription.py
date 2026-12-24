from datetime import date, timedelta
from importlib import import_module

from django.utils import timezone
from rest_framework.test import APIClient

from .models import Plan, Vendor
from .subscription import add_months, record_payment
from .tests import PASSWORD, ShopFixture


class SubscriptionTests(ShopFixture):
    def setUp(self):
        super().setUp()
        self.shop = self.shops['a']['vendor']
        self.today = timezone.localdate()
        self.base = f'/api/vendors/{self.shop.id}'

    def set_end(self, days, kind='paid'):
        self.shop.subscription, self.shop.subscription_ends_on = kind, self.today + timedelta(days=days)
        self.shop.save()

    def status(self, user=None):
        client = self.client_for(user or self.shops['a']['admin'])
        return client.get('/api/users/me/').data['vendor']['subscription']['status']

    def pay(self, client, **extra):
        return client.post(f'{self.base}/payments/', {'period': 'monthly', 'amount': '30000', 'method': 'cash', **extra}, format='json')

    def test_new_shops_start_on_the_trial(self):
        self.assertEqual((self.shop.subscription, self.shop.subscription_ends_on), ('trial', self.today + timedelta(days=14)))
        Plan(pk=1, trial_days=30).save()
        self.assertEqual(Vendor.objects.create(name='Later').subscription_ends_on, self.today + timedelta(days=30))

    def test_shops_from_before_stay_free(self):
        first = import_module('apps.vendors.migrations.0006_subscriptions').Migration.operations[0]
        self.assertEqual(first.field.default, 'free')

    def test_states_by_date(self):
        for days, kind, expected in [(0, 'trial', 'trial'), (0, 'paid', 'active'), (-1, 'trial', 'grace'),
                                     (-5, 'paid', 'grace'), (-6, 'paid', 'ended')]:
            self.set_end(days, kind)
            self.assertEqual(self.status(), expected, (days, kind))

    def test_ended_shop_is_view_only(self):
        self.set_end(-6)
        product = self.shops['a']['product']
        for user in (self.shops['a']['admin'], self.shops['a']['seller']):
            client = self.client_for(user)  # signing in still works
            self.assertEqual(client.get('/api/products/').status_code, 200)
            self.assertEqual(client.get('/api/sales/').status_code, 200)
            for method, url in [('post', '/api/sales/'), ('post', '/api/products/'), ('patch', f'/api/products/{product.id}/'),
                                ('delete', f'/api/products/{product.id}/'), ('put', '/api/vendors/current/'),
                                ('post', '/api/expenses/')]:
                res = getattr(client, method)(url, {}, format='json')
                self.assertEqual(res.status_code, 403, url)
                self.assertIn('subscription has ended', res.data['error']['message'])
            self.assertEqual(client.put('/api/users/update_profile/', {'first_name': 'Neema'}, format='json').status_code, 200)
        # The other shop is not affected
        other = self.client_for(self.shops['b']['admin'])
        self.assertEqual(other.put('/api/vendors/current/', {'name': 'B2'}, format='json').status_code, 200)

    def test_extra_days_still_work(self):
        self.set_end(-5)
        admin = self.client_for(self.shops['a']['admin'])
        self.assertEqual(admin.put('/api/vendors/current/', {'name': 'A2'}, format='json').status_code, 200)

    def test_payment_opens_an_ended_shop(self):
        self.set_end(-40)
        res = self.pay(self.client_for(self.platform))
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual(res.data['subscription']['status'], 'active')
        self.assertEqual(res.data['payments'][0]['starts_on'], self.today.isoformat())
        admin = self.client_for(self.shops['a']['admin'])
        self.assertEqual(admin.put('/api/vendors/current/', {'name': 'A2'}, format='json').status_code, 200)

    def test_payment_adds_to_time_left_and_covers_extra_days(self):
        client = self.client_for(self.platform)
        for days in (10, -3):
            self.set_end(days)
            start = self.today + timedelta(days=days + 1)
            res = self.pay(client, period='yearly')
            row = res.data['payments'][0]
            self.assertEqual(row['starts_on'], start.isoformat())
            self.assertEqual(row['ends_on'], (add_months(start, 12) - timedelta(days=1)).isoformat())
            self.assertEqual(res.data['subscription']['ends_on'], row['ends_on'])

    def test_undo_latest_payment(self):
        client = self.client_for(self.platform)
        before = self.shop.subscription_ends_on
        first = self.pay(client).data['payments'][0]['id']
        second = self.pay(client).data['payments'][0]['id']
        self.assertEqual(client.post(f'{self.base}/payments/{first}/cancel/').status_code, 400)
        self.assertEqual(client.post(f'{self.base}/payments/{second}/cancel/').status_code, 200)
        self.assertEqual(client.post(f'{self.base}/payments/{first}/cancel/').status_code, 200)
        self.shop.refresh_from_db()
        self.assertEqual((self.shop.subscription, self.shop.subscription_ends_on), ('trial', before))
        self.assertEqual(self.client_for(self.shops['a']['admin']).get('/api/payments/records/').data, [])

    def test_undo_keeps_a_date_set_by_hand(self):
        client = self.client_for(self.platform)
        payment = self.pay(client).data['payments'][0]['id']
        day = (self.today + timedelta(days=90)).isoformat()
        client.put(f'{self.base}/subscription/', {'ends_on': day}, format='json')
        self.assertEqual(client.post(f'{self.base}/payments/{payment}/cancel/').data['subscription']['ends_on'], day)

    def test_free_and_date_by_hand(self):
        client = self.client_for(self.platform)
        self.set_end(-40)
        self.assertEqual(client.put(f'{self.base}/subscription/', {'free': True}, format='json').data['subscription']['status'], 'free')
        res = client.put(f'{self.base}/subscription/', {'ends_on': self.today.isoformat()}, format='json')
        self.assertEqual(res.data['subscription']['status'], 'trial')
        self.assertEqual(client.put(f'{self.base}/subscription/', {}, format='json').status_code, 400)

    def test_only_platform_admins_manage_it(self):
        for user in (self.shops['a']['admin'], self.shops['a']['seller']):
            client = self.client_for(user)
            self.assertEqual(self.pay(client).status_code, 403)
            self.assertEqual(client.put(f'{self.base}/subscription/', {'free': True}, format='json').status_code, 403)
            self.assertEqual(client.put('/api/vendors/plan/', {'monthly_price': 1}, format='json').status_code, 403)
            # Nor through their own shop's details
            client.put('/api/vendors/current/', {'subscription': 'free', 'subscription_ends_on': None}, format='json')
        self.shop.refresh_from_db()
        self.assertEqual(self.shop.subscription, 'trial')
        self.assertEqual(self.client_for(self.shops['a']['seller']).get('/api/vendors/current/subscription/').status_code, 403)
        self.assertEqual(APIClient().get('/api/vendors/plan/').status_code, 401)

    def test_plan_is_shown_to_shops(self):
        client = self.client_for(self.platform)
        res = client.put('/api/vendors/plan/', {'monthly_price': '30000'}, format='json')
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(client.put('/api/vendors/plan/', {'monthly_price': '-1'}, format='json').status_code, 400)
        shown = self.client_for(self.shops['a']['admin']).get('/api/vendors/current/subscription/').data['plan']
        self.assertEqual((shown['monthly_price'], shown['yearly_price']), ('30000.00', None))

    def test_shop_sees_which_plan_it_is_on(self):
        self.set_end(3)
        mine = lambda: self.client_for(self.shops['a']['admin']).get('/api/vendors/current/subscription/').data['period']
        self.assertIsNone(mine())
        shop = self.shops['a']['vendor']
        record_payment(shop, None, period='monthly', amount=1, method='cash')
        self.assertEqual(mine(), 'monthly')
        record_payment(shop, None, period='yearly', amount=1, method='cash')
        self.assertEqual(mine(), 'yearly')

    def test_anyone_can_see_the_price(self):
        Plan(pk=1, monthly_price=30000).save()
        res = APIClient().get('/api/vendors/plan/public/')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data, {'monthly_price': '30000.00', 'yearly_price': None, 'vat_percent': 15, 'trial_days': 14})

    def test_due_for_renewal(self):
        client = self.client_for(self.platform)
        self.assertEqual(client.get('/api/vendors/summary/').data['due_vendors'], 0)
        self.set_end(7)
        self.assertEqual(client.get('/api/vendors/summary/').data['due_vendors'], 1)
        self.assertEqual(self.ids(client.get('/api/vendors/?due=true')), {self.shop.id})

    def test_add_months(self):
        self.assertEqual(add_months(date(2027, 1, 31), 1), date(2027, 2, 28))
        self.assertEqual(add_months(date(2026, 12, 24), 1), date(2027, 1, 24))
        self.assertEqual(add_months(date(2028, 2, 29), 12), date(2029, 2, 28))
