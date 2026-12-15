from datetime import timedelta
import json
import os
import re
import runpy
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import SESSION_KEY
from django.core import mail
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from requests import Response

from . import password_reset as recovery
from .models import PasswordResetChallenge, PasswordResetThrottle, User


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class PasswordResetTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email='owner@example.com', name='Người dùng', password='OldSecret!7391',
        )
        self.url = reverse('accounts:forgot_password')
        self.new_password = 'NewStrong!Password7391'

    def send(self, email=None, client=None):
        return (client or self.client).post(self.url, {'action': 'send', 'email': email or self.user.email})

    def otp(self):
        return re.search(r'\b\d{6}\b', mail.outbox[-1].body).group()

    def verify(self):
        return self.client.post(self.url, {'action': 'verify', 'otp': self.otp()})

    def reset(self, password=None, confirmation=None, client=None):
        password = password or self.new_password
        return (client or self.client).post(self.url, {
            'action': 'reset', 'new_password1': password,
            'new_password2': password if confirmation is None else confirmation,
        })

    def test_complete_flow_and_password_is_hashed(self):
        self.assertContains(self.client.get(reverse('accounts:login')), self.url)
        self.assertContains(self.client.get(self.url), 'Gửi mã OTP')
        response = self.send(' OWNER@EXAMPLE.COM ')
        self.assertEqual(response.status_code, 302)
        self.assertEqual(mail.outbox[0].to, [self.user.email])
        self.assertNotIn(self.otp(), self.client.session.values())
        self.assertNotEqual(PasswordResetChallenge.objects.get().otp_hash, self.otp())
        self.assertContains(self.client.get(self.url), 'Xác nhận mã OTP')
        self.assertEqual(self.verify().status_code, 302)
        self.assertContains(self.client.get(self.url), 'Lưu mật khẩu mới')
        self.assertRedirects(self.reset(), reverse('accounts:password_reset_done'))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(self.new_password))
        self.assertFalse(self.user.check_password('OldSecret!7391'))
        self.assertFalse(PasswordResetChallenge.objects.exists())
        self.assertNotIn(recovery.SESSION_KEY, self.client.session)
        self.assertNotIn(SESSION_KEY, self.client.session)
        self.assertTrue(self.client.login(username=self.user.email, password=self.new_password))

    def test_unknown_and_inactive_accounts_have_same_send_response(self):
        known = self.send()
        unknown = self.send('missing@example.com', Client())
        self.user.is_active = False
        self.user.save()
        inactive = self.send('OWNER@example.com', Client())
        self.assertEqual(known.url, unknown.url)
        # Same normalized email is rate limited even from another browser.
        self.assertEqual(inactive.status_code, 429)
        self.assertEqual(len(mail.outbox), 1)

    def test_inactive_and_unusable_password_do_not_send(self):
        self.user.is_active = False
        self.user.save()
        self.assertEqual(self.send().status_code, 302)
        self.assertFalse(PasswordResetChallenge.objects.exists())
        self.assertEqual(len(mail.outbox), 0)
        self.user.is_active = True
        self.user.set_unusable_password()
        self.user.save()
        self.allow_resend()
        self.assertEqual(self.send().status_code, 302)
        self.assertFalse(PasswordResetChallenge.objects.exists())
        self.assertEqual(len(mail.outbox), 0)

    def test_invalid_email_is_rejected(self):
        response = self.send('invalid')
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, 'địa chỉ email hợp lệ', status_code=400)
        self.assertFalse(PasswordResetThrottle.objects.exists())

    def test_reset_requires_otp_and_original_browser(self):
        self.send()
        self.assertEqual(self.reset().status_code, 400)
        other_client = Client()
        self.assertEqual(other_client.post(self.url, {'action': 'verify', 'otp': self.otp()}).status_code, 400)
        self.verify()
        self.assertEqual(self.reset(client=other_client).status_code, 400)
        self.assertEqual(self.reset().status_code, 302)

    def test_wrong_otp_limit_includes_malformed_submissions(self):
        self.send()
        otp = self.otp()
        for value in ['bad', '', '1234567', '１２３４５６', '000000' if otp != '000000' else '111111']:
            response = self.client.post(self.url, {'action': 'verify', 'otp': value})
            self.assertEqual(response.status_code, 400)
        self.assertEqual(PasswordResetChallenge.objects.get().attempts, 5)
        self.assertEqual(self.verify().status_code, 400)
        self.assertEqual(self.reset().status_code, 400)

    def test_correct_fifth_attempt_is_accepted(self):
        self.send()
        PasswordResetChallenge.objects.update(attempts=4)
        self.assertEqual(self.verify().status_code, 302)
        self.assertEqual(self.reset().status_code, 302)

    def test_expired_otp_is_rejected(self):
        self.send()
        PasswordResetChallenge.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.verify().status_code, 400)
        self.assertEqual(self.reset().status_code, 400)

    def test_expired_verified_grant_is_rejected(self):
        self.send()
        self.verify()
        PasswordResetChallenge.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.reset().status_code, 400)

    def test_otp_cannot_be_reused_to_extend_verified_grant(self):
        self.send()
        otp = self.otp()
        self.verify()
        expiry = PasswordResetChallenge.objects.get().expires_at
        self.assertEqual(self.client.post(self.url, {'action': 'verify', 'otp': otp}).status_code, 400)
        self.assertEqual(PasswordResetChallenge.objects.get().expires_at, expiry)

    def test_new_password_validation_and_confirmation(self):
        self.send()
        self.verify()
        for password, confirmation in [('12345678', None), ('short', None), (self.new_password, 'mismatch')]:
            self.assertEqual(self.reset(password, confirmation).status_code, 400)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('OldSecret!7391'))
        self.assertEqual(self.reset().status_code, 302)

    def allow_resend(self):
        PasswordResetThrottle.objects.update(last_sent_at=timezone.now() - timedelta(seconds=61))

    def test_resend_cooldown_and_replacement_invalidates_old_browser(self):
        self.send()
        old_session = self.client.session[recovery.SESSION_KEY]
        self.assertEqual(self.client.post(self.url, {'action': 'resend'}).status_code, 429)
        self.assertEqual(len(mail.outbox), 1)
        self.allow_resend()
        second_browser = Client()
        self.assertEqual(self.send(client=second_browser).status_code, 302)
        self.assertNotEqual(str(PasswordResetChallenge.objects.get().pk), old_session)
        self.assertEqual(self.verify().status_code, 400)
        self.assertEqual(second_browser.post(self.url, {'action': 'verify', 'otp': self.otp()}).status_code, 302)

    def test_resend_in_original_browser(self):
        self.send()
        previous = self.client.session[recovery.SESSION_KEY]
        self.allow_resend()
        self.assertEqual(self.client.post(self.url, {'action': 'resend'}).status_code, 302)
        self.assertNotEqual(previous, self.client.session[recovery.SESSION_KEY])
        self.assertEqual(self.verify().status_code, 302)

    def test_email_hourly_limit_and_window_recovery(self):
        for _ in range(5):
            self.assertEqual(self.send().status_code, 302)
            self.allow_resend()
        self.assertEqual(self.send().status_code, 429)
        PasswordResetThrottle.objects.update(window_start=timezone.now() - timedelta(hours=1, seconds=1))
        self.assertEqual(self.send().status_code, 302)

    def test_ip_hourly_limit_across_different_emails(self):
        for number in range(20):
            self.assertEqual(self.send(f'unknown{number}@example.com').status_code, 302)
        self.assertEqual(self.send('another@example.com').status_code, 429)

    def test_email_failure_does_not_create_grant_or_invalidate_previous_otp(self):
        self.send()
        previous = PasswordResetChallenge.objects.get().pk
        self.allow_resend()
        with patch('accounts.password_reset.send_mail', side_effect=OSError('mail unavailable')):
            self.assertEqual(self.client.post(self.url, {'action': 'resend'}).status_code, 503)
        self.assertEqual(PasswordResetChallenge.objects.get().pk, previous)
        self.assertEqual(self.verify().status_code, 302)

    def test_silent_email_failure_is_reported(self):
        with patch('accounts.password_reset.send_mail', return_value=0):
            self.assertEqual(self.send().status_code, 503)
        self.assertFalse(PasswordResetChallenge.objects.exists())
        self.assertNotIn(recovery.SESSION_KEY, self.client.session)

    def test_account_changes_invalidate_grant(self):
        for changes in [{'is_active': False}, {'email': 'changed@example.com'}, {'password': 'changed-hash'}]:
            with self.subTest(changes=changes):
                User.objects.filter(pk=self.user.pk).update(is_active=True, email='owner@example.com')
                self.user.refresh_from_db()
                self.allow_resend()
                self.send()
                self.verify()
                User.objects.filter(pk=self.user.pk).update(**changes)
                self.assertEqual(self.reset().status_code, 400)

    def test_reset_invalidates_existing_login_sessions(self):
        logged_in = Client()
        logged_in.force_login(self.user)
        self.send()
        self.verify()
        self.reset()
        self.assertFalse(logged_in.get(self.url).wsgi_request.user.is_authenticated)

    def test_consumed_grant_cannot_be_replayed(self):
        self.send()
        self.verify()
        old_session = dict(self.client.session)
        self.reset()
        session = self.client.session
        session.update(old_session)
        session.save()
        self.assertEqual(self.reset().status_code, 400)

    def test_csrf_cache_and_http_method_protection(self):
        csrf_client = Client(enforce_csrf_checks=True)
        self.assertEqual(self.send(client=csrf_client).status_code, 403)
        response = self.client.get(self.url)
        self.assertIn('no-store', response['Cache-Control'])
        self.assertEqual(self.client.put(self.url).status_code, 405)

    def test_changing_email_retains_email_form_on_delivery_failure(self):
        self.send()
        self.user.email = 'new-owner@example.com'
        self.user.save(update_fields=['email'])
        with patch('accounts.password_reset.send_mail', side_effect=OSError('mail unavailable')):
            response = self.send(self.user.email)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.context['stage'], 'email')
        self.assertContains(response, 'value="new-owner@example.com"', status_code=503)

    def test_changing_email_retains_email_form_on_rate_limit(self):
        self.send()
        response = self.send()
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.context['stage'], 'email')
        self.assertContains(response, 'value="owner@example.com"', status_code=429)

    def test_admin_reset_links_to_admin_login(self):
        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        self.send()
        self.verify()
        response = self.reset()
        done = self.client.get(response.url)
        self.assertContains(done, f'href="{reverse("core:admin_login")}"')

    @patch('accounts.password_reset.secrets.randbelow', return_value=42)
    def test_otp_with_leading_zeros(self, random_number):
        self.send()
        self.assertEqual(self.otp(), '000042')
        self.assertEqual(self.verify().status_code, 302)
        self.assertEqual(self.reset().status_code, 302)


@override_settings(
    EMAIL_BACKEND='anymail.backends.brevo.EmailBackend',
    ANYMAIL={'BREVO_API_KEY': 'test-only-key', 'REQUESTS_TIMEOUT': 15},
    DEFAULT_FROM_EMAIL='TechGear <sender@example.com>',
)
class BrevoPasswordResetTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email='brevo-owner@example.com', name='Brevo test', password='Initial!Secret7391',
        )
        self.url = reverse('accounts:forgot_password')

    def api_response(self, status, body):
        response = Response()
        response.status_code = status
        response.headers['Content-Type'] = 'application/json'
        response.encoding = 'utf-8'
        response._content = json.dumps(body).encode()
        return response

    @patch('requests.Session.request')
    def test_complete_flow_through_brevo_backend(self, request):
        request.return_value = self.api_response(201, {'messageId': '<test@example.com>'})
        response = self.client.post(self.url, {'action': 'send', 'email': self.user.email})
        self.assertEqual(response.status_code, 302)
        request.assert_called_once()
        params = request.call_args.kwargs
        self.assertEqual(params['url'], 'https://api.brevo.com/v3/smtp/email')
        self.assertEqual(params['headers']['api-key'], 'test-only-key')
        self.assertEqual(params['timeout'], 15)
        payload = json.loads(params['data'])
        self.assertEqual(payload['to'], [{'email': self.user.email}])
        self.assertEqual(payload['sender']['email'], 'sender@example.com')
        otp = re.search(r'\b\d{6}\b', payload['textContent']).group()
        self.assertEqual(self.client.post(self.url, {'action': 'verify', 'otp': otp}).status_code, 302)
        response = self.client.post(self.url, {
            'action': 'reset', 'new_password1': 'Updated!Secret7391', 'new_password2': 'Updated!Secret7391',
        })
        self.assertRedirects(response, reverse('accounts:password_reset_done'))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('Updated!Secret7391'))
        self.assertFalse(PasswordResetChallenge.objects.filter(user=self.user).exists())

    @patch('requests.Session.request')
    def test_brevo_api_rejections_do_not_create_grants(self, request):
        for status in (401, 429):
            with self.subTest(status=status):
                PasswordResetThrottle.objects.all().delete()
                request.return_value = self.api_response(status, {'code': 'unauthorized' if status == 401 else 'too_many_requests', 'message': 'test-only rejection'})
                response = self.client.post(self.url, {'action': 'send', 'email': self.user.email})
                self.assertEqual(response.status_code, 503)
                self.assertFalse(PasswordResetChallenge.objects.exists())
                self.assertNotIn(recovery.SESSION_KEY, self.client.session)

    def test_backend_selection_uses_brevo_key_and_keeps_smtp_fallback(self):
        for key, expected in [
            ('test-only-key', 'anymail.backends.brevo.EmailBackend'),
            ('', 'django.core.mail.backends.smtp.EmailBackend'),
        ]:
            with self.subTest(key=bool(key)), patch.dict(os.environ, {'BREVO_API_KEY': key}):
                config = runpy.run_path(str(settings.BASE_DIR / 'techgear/settings.py'))
                self.assertEqual(config['EMAIL_BACKEND'], expected)
                self.assertEqual(config['EMAIL_TIMEOUT'], 15)
                if key:
                    self.assertEqual(config['ANYMAIL']['REQUESTS_TIMEOUT'], 15)
