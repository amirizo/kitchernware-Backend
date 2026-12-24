import re
from datetime import timedelta
from unittest.mock import patch

from django.core import mail
from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.users.models import EmailCode, User
from apps.vendors.models import Vendor

PASSWORD, NEW = 'Kitchen-2026!', 'Another-2027!'


class EmailCodeTests(TestCase):
    def setUp(self):
        cache.clear()
        self.shop = Vendor.objects.create(name='Duka', slug='duka')
        self.user = User.objects.create_user(
            username='asha', email='asha@example.com', password=PASSWORD, role='admin', vendor=self.shop, first_name='Asha')
        self.api = APIClient()

    def post(self, path, data, client=None):
        return (client or self.api).post(f'/api/auth/{path}/', data, format='json')

    def login(self, password=PASSWORD):
        return self.post('login', {'email': 'asha@example.com', 'password': password})

    def signed_in(self, access):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f'Bearer {access}')
        return client

    def code(self):
        return re.search(r'^\s*(\d{6})\s*$', mail.outbox[-1].body, re.M).group(1)

    def wrong(self):
        return '000000' if self.code() != '000000' else '111111'

    def later(self, **delta):
        for c in EmailCode.objects.all():
            EmailCode.objects.filter(pk=c.pk).update(
                created_at=c.created_at - timedelta(**delta), expires_at=c.expires_at - timedelta(**delta))

    def test_signs_in_with_only_a_password_unless_two_factor_is_on(self):
        res = self.login()
        self.assertEqual((res.status_code, res.data['user']['email']), (200, 'asha@example.com'))
        self.assertEqual(mail.outbox, [])

    def test_two_factor_needs_the_emailed_code(self):
        User.objects.update(two_factor=True)
        self.assertEqual(self.login('wrong').status_code, 401)
        self.assertEqual(mail.outbox, [])
        res = self.login()
        self.assertNotIn('access', res.data)
        self.assertEqual(res.data['sent_to'], 'a***a@example.com')
        challenge = res.data['challenge']
        self.assertEqual(self.post('login/code', {'challenge': 'made-up', 'code': self.code()}).status_code, 400)
        self.assertEqual(self.post('login/code', {'challenge': challenge, 'code': self.wrong()}).status_code, 400)
        good = {'challenge': challenge, 'code': self.code()}
        res = self.post('login/code', good)
        self.assertEqual(self.signed_in(res.data['access']).get('/api/users/me/').status_code, 200)
        # A code works once
        self.assertEqual(self.post('login/code', good).status_code, 400)

    def test_a_code_stops_working_after_five_wrong_tries_or_ten_minutes(self):
        User.objects.update(two_factor=True)
        challenge = self.login().data['challenge']
        for _ in range(5):
            self.post('login/code', {'challenge': challenge, 'code': self.wrong()})
        self.assertEqual(self.post('login/code', {'challenge': challenge, 'code': self.code()}).status_code, 400)
        self.assertEqual(self.post('login/resend', {'challenge': challenge}).status_code, 200)
        self.assertEqual(len(mail.outbox), 2)
        self.later(minutes=11)
        self.assertEqual(self.post('login/code', {'challenge': challenge, 'code': self.code()}).status_code, 400)

    def test_only_one_code_a_minute_and_the_new_one_replaces_the_old(self):
        User.objects.update(two_factor=True)
        challenge = self.login().data['challenge']
        old = self.code()
        self.post('login/resend', {'challenge': challenge})
        self.assertEqual(len(mail.outbox), 1)
        self.later(minutes=2)
        self.post('login/resend', {'challenge': challenge})
        self.assertEqual(len(mail.outbox), 2)
        if old != self.code():
            self.assertEqual(self.post('login/code', {'challenge': challenge, 'code': old}).status_code, 400)

    def test_says_so_when_the_code_could_not_be_sent(self):
        User.objects.update(two_factor=True)
        with patch('apps.users.security.mail.send', side_effect=OSError):
            self.assertEqual(self.login().status_code, 503)
        self.assertEqual(self.login().status_code, 200)  # can try again at once

    def test_reset_a_forgotten_password(self):
        tokens = self.login().data
        old = self.signed_in(tokens['access'])
        User.objects.update(date_joined=timezone.now())
        self.assertEqual(self.post('password/forgot', {'email': 'ASHA@example.com'}).status_code, 200)
        code, data = self.code(), {'email': 'asha@example.com', 'new_password': NEW}
        self.assertEqual(self.post('password/reset', {**data, 'code': self.wrong()}).status_code, 400)
        res = self.post('password/reset', {**data, 'new_password': '123', 'code': code})
        self.assertIn('new_password', res.data['error']['field_errors'])
        with patch('apps.users.security.timezone.now', return_value=timezone.now() + timedelta(seconds=2)):
            self.assertEqual(self.post('password/reset', {**data, 'code': code}).status_code, 200)
        self.assertEqual(self.login().status_code, 401)
        # Whoever was signed in is out, and can't get back in with a refresh token
        self.assertEqual(old.get('/api/users/me/').status_code, 401)
        self.assertEqual(self.post('refresh', {'refresh': tokens['refresh']}).status_code, 401)
        self.assertEqual(self.post('password/reset', {**data, 'code': code}).status_code, 400)
        self.assertEqual(mail.outbox[-1].subject, 'Your password was changed')

    def test_reset_does_not_tell_who_has_an_account(self):
        known = self.post('password/forgot', {'email': 'asha@example.com'})
        unknown = self.post('password/forgot', {'email': 'nobody@example.com'})
        self.assertEqual((known.status_code, known.data), (unknown.status_code, unknown.data))
        self.assertEqual(len(mail.outbox), 1)
        tries = [self.post('password/reset', {'email': e, 'code': self.wrong(), 'new_password': NEW}).data
                 for e in ('asha@example.com', 'nobody@example.com')]
        self.assertEqual(*tries)

    def test_a_reset_code_can_not_be_used_to_sign_in(self):
        User.objects.update(two_factor=True)
        challenge = self.login().data['challenge']
        self.post('password/forgot', {'email': 'asha@example.com'})
        self.assertEqual(self.post('login/code', {'challenge': challenge, 'code': self.code()}).status_code, 400)

    def test_sessions_can_be_refreshed(self):
        res = self.post('refresh', {'refresh': self.login().data['refresh']})
        self.assertEqual(self.signed_in(res.data['access']).get('/api/users/me/').status_code, 200)

    def test_turn_two_factor_on_and_off(self):
        me = self.signed_in(self.login().data['access'])
        self.assertEqual(self.post('two-factor/start', {}, me).status_code, 200)
        self.assertEqual(self.post('two-factor/on', {'code': self.wrong()}, me).status_code, 400)
        self.assertEqual(self.post('two-factor/on', {'code': self.code()}, me).status_code, 200)
        self.assertEqual(mail.outbox[-1].subject, 'Two-factor sign-in is on')
        self.assertTrue(me.get('/api/settings/profile/').data['two_factor'])
        self.assertEqual(self.post('two-factor/off', {'password': 'wrong'}, me).status_code, 400)
        self.assertEqual(self.post('two-factor/off', {'password': PASSWORD}, me).status_code, 200)
        self.assertIn('access', self.login().data)
        self.assertEqual(APIClient().post('/api/auth/two-factor/start/').status_code, 401)

    def test_an_administrator_can_let_a_locked_out_seller_back_in(self):
        seller = User.objects.create_user(
            username='juma', email='juma@example.com', password=PASSWORD, role='seller', vendor=self.shop, two_factor=True)
        me = self.signed_in(self.login().data['access'])
        me.post(f'/api/users/{seller.pk}/reset_password/', {'new_password': NEW}, format='json')
        self.assertIn('access', self.post('login', {'email': 'juma@example.com', 'password': NEW}).data)
        self.assertEqual((mail.outbox[-1].to, NEW in mail.outbox[-1].body), (['juma@example.com'], False))

    def test_the_email_can_not_be_changed_from_the_profile(self):
        me = self.signed_in(self.login().data['access'])
        me.put('/api/users/update_profile/', {'email': 'thief@example.com'}, format='json')
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, 'asha@example.com')
