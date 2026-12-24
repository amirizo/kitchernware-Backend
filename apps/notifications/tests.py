from datetime import timedelta
from unittest.mock import patch

from django.core import mail
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.products.models import Product
from apps.users.models import User
from apps.vendors.models import Plan, Vendor

from .alerts import send_all


class AlertTests(TestCase):
    def setUp(self):
        self.shop = Vendor.objects.create(name='Duka <b>', slug='duka', subscription=Vendor.FREE)
        self.admin = self.member('asha', 'admin')
        self.member('juma', 'seller')
        self.member('gone', 'admin', is_active=False)

    def member(self, name, role, **extra):
        return User.objects.create_user(
            username=name, email=f'{name}@example.com', password='x', role=role, vendor=self.shop, **extra)

    def product(self, name, stock, **extra):
        return Product.objects.create(vendor=self.shop, name=name, sku=name, price=10, cost_price=5, stock=stock, min_stock=5, **extra)

    def sent(self):
        mail.outbox.clear()
        send_all()
        return [m.subject for m in mail.outbox]

    def test_low_stock_goes_to_active_admins_and_only_when_something_new_runs_low(self):
        lamp = self.product('Lamp', 0)
        self.product('Shoes', 5)
        self.product('Plenty', 6)
        self.product('Archived', 0, is_active=False)
        self.assertEqual(self.sent(), ['Duka <b>: 2 products are running low'])
        self.assertEqual(mail.outbox[0].to, ['asha@example.com'])
        html = mail.outbox[0].alternatives[0][0]
        self.assertIn('Out of stock', html)
        self.assertIn('Duka &lt;b&gt;', html)
        self.assertNotIn('Plenty', html)
        self.assertEqual(self.sent(), [])
        Product.objects.filter(pk=lamp.pk).update(stock=20)
        self.assertEqual(self.sent(), [])
        Product.objects.filter(pk=lamp.pk).update(stock=1)
        self.assertEqual(len(self.sent()), 1)

    def test_an_alert_that_failed_is_sent_next_time(self):
        self.product('Lamp', 0)
        with patch('apps.notifications.alerts.mail.send', side_effect=OSError), self.assertLogs('apps', 'ERROR'):
            self.assertEqual(self.sent(), [])
        self.assertEqual(len(self.sent()), 1)

    def test_subscription_is_announced_once_at_each_step(self):
        Plan.objects.create(pk=1, grace_days=5)
        seen = []
        for left in (8, 7, 6, 1, 0, -1, -5, -6, -30):
            Vendor.objects.filter(pk=self.shop.pk).update(subscription=Vendor.TRIAL, subscription_ends_on=timezone.localdate())
            with patch('apps.vendors.subscription.timezone.localdate', return_value=timezone.localdate() - timedelta(days=left)):
                seen.append(self.sent())
        self.assertEqual(seen, [
            [], ['Your free trial ends in 7 days'], [], ['Your free trial ends tomorrow'], [],
            ['Your free trial has ended'], [], ['Your shop is now view only'], []])

    def test_a_shop_can_turn_alerts_off(self):
        self.product('Lamp', 0)
        client = APIClient()
        client.force_authenticate(self.admin)
        res = client.put('/api/vendors/current/', {'alert_low_stock': False, 'alert_subscription': False}, format='json')
        self.assertEqual((res.data['alert_low_stock'], res.data['alert_subscription']), (False, False))
        Vendor.objects.update(subscription=Vendor.TRIAL, subscription_ends_on=timezone.localdate())
        self.assertEqual(self.sent(), [])
