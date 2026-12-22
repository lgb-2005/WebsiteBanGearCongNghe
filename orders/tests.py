import hashlib
import hmac
import os
import urllib.parse
from decimal import Decimal
from unittest.mock import patch

from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from orders.models import Order
from techgear.settings import _env_bool, _env_hosts


class SettingsEnvironmentTests(TestCase):
    def test_environment_helpers_parse_false_and_hosts(self):
        with patch.dict(
            os.environ,
            {
                'TEST_DEBUG_VALUE': 'False',
                'TEST_ALLOWED_HOSTS': 'example.com, api.example.com ,',
            },
        ):
            self.assertFalse(_env_bool('TEST_DEBUG_VALUE', default=True))
            self.assertEqual(
                _env_hosts('TEST_ALLOWED_HOSTS'),
                ['example.com', 'api.example.com'],
            )


@override_settings(
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    SITE_URL='https://shop.example.com',
)
class OrderEmailLinkTests(TestCase):
    def setUp(self):
        self.order = Order.objects.create(
            order_code='DHEMAILTEST01',
            receiver_name='Email Test',
            receiver_phone='0900000000',
            receiver_email='email@example.com',
            shipping_address='Ho Chi Minh City',
            total_price=Decimal('150000.00'),
            payment_method='cod',
            payment_status='pending',
            status='pending',
        )
        self.order_detail_url = 'https://shop.example.com/orders/DHEMAILTEST01/'

    def test_confirmation_email_contains_order_detail_link(self):
        from orders.email import send_order_confirmation

        send_order_confirmation(self.order)

        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(self.order_detail_url, mail.outbox[0].body)
        self.assertIn(self.order_detail_url, mail.outbox[0].alternatives[0][0])

    def test_status_update_email_contains_order_detail_link(self):
        from orders.email import send_order_status_update

        send_order_status_update(self.order, 'pending', 'processing')

        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(self.order_detail_url, mail.outbox[0].body)
        self.assertIn(self.order_detail_url, mail.outbox[0].alternatives[0][0])


@override_settings(VNPAY_HASH_SECRET='test-vnpay-secret')
class VNPayCallbackTests(TestCase):
    def setUp(self):
        self.order = Order.objects.create(
            order_code='DHVNPAYTEST01',
            receiver_name='VNPay Test',
            receiver_phone='0900000000',
            receiver_email='vnpay@example.com',
            shipping_address='Ho Chi Minh City',
            total_price=Decimal('150000.00'),
            payment_method='vnpay',
            payment_status='pending',
            status='pending',
        )

    def _signed_params(self, **overrides):
        params = {
            'vnp_Amount': str(int(self.order.total_price * 100)),
            'vnp_ResponseCode': '00',
            'vnp_TmnCode': 'TESTCODE',
            'vnp_TxnRef': self.order.order_code,
            'vnp_TransactionStatus': '00',
            'vnp_Version': '2.1.0',
        }
        params.update(overrides)
        query_string = urllib.parse.urlencode(sorted(params.items()))
        params['vnp_SecureHash'] = hmac.new(
            b'test-vnpay-secret',
            query_string.encode('utf-8'),
            hashlib.sha512,
        ).hexdigest()
        return params

    def test_ipn_confirms_valid_payment_once(self):
        with patch('orders.email._send_in_background') as send_mock:
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client.get(reverse('orders:vnpay_ipn'), self._signed_params())

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'RspCode': '00', 'Message': 'Confirm Success'})
        self.order.refresh_from_db()
        self.assertEqual(self.order.payment_status, 'paid')
        self.assertEqual(send_mock.call_count, 2)

    def test_ipn_rejects_invalid_checksum_without_updating_order(self):
        params = self._signed_params(vnp_SecureHash='invalid')
        response = self.client.get(reverse('orders:vnpay_ipn'), params)

        self.assertEqual(response.json(), {'RspCode': '97', 'Message': 'Invalid Checksum'})
        self.order.refresh_from_db()
        self.assertEqual(self.order.payment_status, 'pending')

    def test_ipn_rejects_invalid_amount_without_updating_order(self):
        response = self.client.get(
            reverse('orders:vnpay_ipn'),
            self._signed_params(vnp_Amount='1'),
        )

        self.assertEqual(response.json(), {'RspCode': '04', 'Message': 'Invalid Amount'})
        self.order.refresh_from_db()
        self.assertEqual(self.order.payment_status, 'pending')

    def test_ipn_reports_missing_order(self):
        response = self.client.get(
            reverse('orders:vnpay_ipn'),
            self._signed_params(vnp_TxnRef='DHUNKNOWN'),
        )

        self.assertEqual(response.json(), {'RspCode': '01', 'Message': 'Order not Found'})

    def test_duplicate_ipn_does_not_send_duplicate_notifications(self):
        with patch('orders.email._send_in_background') as send_mock:
            with self.captureOnCommitCallbacks(execute=True):
                self.client.get(reverse('orders:vnpay_ipn'), self._signed_params())
            response = self.client.get(reverse('orders:vnpay_ipn'), self._signed_params())

        self.assertEqual(response.json(), {'RspCode': '02', 'Message': 'Order already confirmed'})
        self.assertEqual(send_mock.call_count, 2)

    def test_return_url_then_ipn_is_idempotent(self):
        with patch('orders.email._send_in_background') as send_mock:
            with self.captureOnCommitCallbacks(execute=True):
                return_response = self.client.get(
                    reverse('orders:vnpay_return'),
                    self._signed_params(),
                )
            ipn_response = self.client.get(reverse('orders:vnpay_ipn'), self._signed_params())

        self.assertEqual(return_response.status_code, 302)
        self.assertEqual(ipn_response.json(), {'RspCode': '02', 'Message': 'Order already confirmed'})
        self.assertEqual(send_mock.call_count, 2)

    def test_return_url_redirects_to_payment_result_page(self):
        with patch('orders.email._send_in_background'):
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client.get(
                    reverse('orders:vnpay_return'),
                    self._signed_params(),
                )

        self.assertRedirects(response, reverse('orders:vnpay_payment_result'))
        result_response = self.client.get(reverse('orders:vnpay_payment_result'))
        self.assertContains(result_response, 'Thanh toán thành công')
        self.assertContains(result_response, self.order.order_code)

    def test_ipn_then_return_url_is_idempotent(self):
        with patch('orders.email._send_in_background') as send_mock:
            with self.captureOnCommitCallbacks(execute=True):
                ipn_response = self.client.get(reverse('orders:vnpay_ipn'), self._signed_params())
            return_response = self.client.get(
                reverse('orders:vnpay_return'),
                self._signed_params(),
            )

        self.assertEqual(ipn_response.json(), {'RspCode': '00', 'Message': 'Confirm Success'})
        self.assertEqual(return_response.status_code, 302)
        self.assertEqual(send_mock.call_count, 2)

    def test_failed_callback_does_not_mark_payment_as_paid(self):
        response = self.client.get(
            reverse('orders:vnpay_ipn'),
            self._signed_params(vnp_ResponseCode='24'),
        )

        self.assertEqual(response.json(), {'RspCode': '00', 'Message': 'Confirm Success'})
        self.order.refresh_from_db()
        self.assertEqual(self.order.payment_status, 'pending')

    def test_ipn_accepts_only_get_requests(self):
        response = self.client.post(reverse('orders:vnpay_ipn'), self._signed_params())
        self.assertEqual(response.status_code, 405)


class OrderModelsServicesAndViewsTests(TestCase):
    def setUp(self):
        from accounts.models import User
        from products.models import Brand, Category, Product

        self.user = User.objects.create_user(
            email='orderuser@example.com',
            password='password123',
            name='Order User',
            phone='0901234567',
        )
        self.category = Category.objects.create(name='Chuột', slug='chuot-order')
        self.brand = Brand.objects.create(name='Razer')
        self.product = Product.objects.create(
            name='Razer Viper',
            slug='razer-viper',
            category=self.category,
            brand=self.brand,
            price=Decimal('1000000'),
            discount_price=Decimal('900000'),
            stock=5,
        )

    def test_customer_and_order_model_effective_fields_and_filters(self):
        from orders.models import Customer, OrderItem
        from orders.templatetags.order_filters import vnd

        self.assertEqual(vnd(1500000), '1.500.000')
        self.assertEqual(vnd('not-a-number'), 'not-a-number')

        cust = Customer.objects.create(user=self.user, full_name='', email='', phone='')
        self.assertIn('Customer #', str(cust))

        order = Order.objects.create(
            order_code='DHTESTMODEL1',
            customer=cust,
            receiver_name='',
            receiver_phone='',
            receiver_email='',
            shipping_address='HCM',
            total_price=Decimal('900000'),
            payment_method='cod',
        )
        self.assertEqual(order.effective_customer_name, 'Order User')
        self.assertEqual(order.effective_customer_email, 'orderuser@example.com')
        self.assertEqual(order.effective_customer_phone, '0901234567')
        self.assertIn('DHTESTMODEL1', str(order))

        cust.full_name = 'Custom Name'
        cust.email = 'custom@example.com'
        cust.phone = '0999888777'
        cust.save()
        self.assertEqual(str(cust), 'custom@example.com')
        self.assertEqual(order.effective_customer_name, 'Custom Name')
        self.assertEqual(order.effective_customer_email, 'custom@example.com')
        self.assertEqual(order.effective_customer_phone, '0999888777')

        item = OrderItem.objects.create(order=order, product=self.product, quantity=2, price=Decimal('900000'))
        self.assertEqual(str(item), f'2 x {self.product.name}')

    def test_order_services_helpers_and_customer_linking(self):
        from accounts.models import User
        from orders.models import Customer
        from orders.services import (
            _normalize_email,
            _normalize_phone,
            delete_pending_vnpay_order,
            get_or_create_customer_for_checkout,
            link_customer_to_user,
            link_customer_to_user_by_email,
            validate_checkout_data,
        )

        self.assertEqual(_normalize_email('  USER@Example.COM '), 'user@example.com')
        self.assertEqual(_normalize_phone('+84 901-234.567'), '0901234567')
        self.assertEqual(_normalize_phone('84901234567'), '0901234567')

        res_missing = validate_checkout_data({'full_name': 'A'}, is_guest=True)
        self.assertFalse(res_missing['success'])

        guest_cust = Customer.objects.create(full_name='', email='guest@example.com', phone='0911222333')
        linked = link_customer_to_user_by_email(self.user)
        self.assertIsNone(linked)

        user2 = User.objects.create_user(
            email='guest@example.com',
            password='pw',
            name='Guest Name',
            phone='0911222333',
        )
        linked2 = link_customer_to_user(user2)
        self.assertEqual(linked2.id, guest_cust.id)
        self.assertEqual(linked2.user, user2)
        self.assertEqual(link_customer_to_user(user2).id, guest_cust.id)

        # Customer lookup/creation for checkout
        c1 = get_or_create_customer_for_checkout(None, 'Guest 2', 'g2@example.com', '0922333444')
        self.assertIsNotNone(c1.id)
        c2 = get_or_create_customer_for_checkout(self.user, 'Order User', 'orderuser@example.com', '0922333444')
        self.assertEqual(c2.id, c1.id)
        self.assertEqual(c2.user, self.user)

        # Delete pending vnpay order
        vnp_order = Order.objects.create(
            order_code='DHVNPDEL1',
            receiver_name='Test',
            receiver_phone='0900000000',
            shipping_address='HCM',
            total_price=Decimal('100000'),
            payment_method='vnpay',
            payment_status='pending',
        )
        delete_pending_vnpay_order(vnp_order.id)
        self.assertFalse(Order.objects.filter(id=vnp_order.id).exists())
        delete_pending_vnpay_order(999999)  # non-existent safe no-op

    @override_settings(
        EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
        VNPAY_TMN_CODE='TESTTMN',
        VNPAY_HASH_SECRET='testsecret',
        VNPAY_URL='https://sandbox.vnpayment.vn/paymentv2/vpcpay.html',
        VNPAY_RETURN_URL='http://localhost:8000/orders/payment/vnpay/return/',
    )
    def test_checkout_place_order_and_order_detail_views(self):
        from cart.models import CartItem
        from orders.email import send_new_order_notification_to_admin, send_order_status_update

        # Guest checkout view and place order
        session = self.client.session
        session['cart'] = {str(self.product.id): 2}
        session.save()

        checkout_res = self.client.get(reverse('orders:checkout'))
        self.assertEqual(checkout_res.status_code, 200)
        self.assertFalse(checkout_res.context['has_stock_error'])

        with patch('orders.email._send_in_background'):
            place_res = self.client.post(
                reverse('orders:place_order'),
                {
                    'full_name': 'Khách Lẻ',
                    'phone': '0988777666',
                    'email': 'khachle@example.com',
                    'province_code': '79',
                    'province_name': 'TP.HCM',
                    'ward_code': '001',
                    'ward_name': 'Phường 1',
                    'street_address': '123 Lê Lợi',
                    'payment_method': 'cod',
                },
            )
        data = place_res.json()
        self.assertTrue(data['success'])
        order_obj = Order.objects.get(order_code=data['order_code'])
        send_new_order_notification_to_admin(order_obj)
        send_order_status_update(order_obj, 'pending', 'invalid_status')

        # Authenticated checkout & VNPay place_order & order_detail
        self.client.force_login(self.user)
        CartItem.objects.create(user=self.user, product=self.product, quantity=1)
        checkout_auth_res = self.client.get(reverse('orders:checkout'))
        self.assertEqual(checkout_auth_res.status_code, 200)

        vnp_res = self.client.post(
            reverse('orders:place_order'),
            {
                'full_name': 'Order User',
                'phone': '0901234567',
                'email': 'orderuser@example.com',
                'province_code': '79',
                'province_name': 'TP.HCM',
                'ward_code': '001',
                'ward_name': 'Phường 1',
                'street_address': '456 Nguyễn Huệ',
                'payment_method': 'vnpay',
            },
            HTTP_X_FORWARDED_FOR='10.0.0.1, 10.0.0.2',
        )
        vnp_data = vnp_res.json()
        self.assertTrue(vnp_data['success'])
        self.assertIn('vnp_SecureHash=', vnp_data['redirect_url'])

        detail_res = self.client.get(reverse('orders:order_detail', args=[vnp_data['redirect_url'].split('vnp_TxnRef=')[1].split('&')[0]]))
        self.assertEqual(detail_res.status_code, 200)

        res_404 = self.client.get(reverse('orders:order_detail', args=['DHNOTFOUND']))
        self.assertEqual(res_404.status_code, 404)

        # vnpay_payment_result without session redirects to checkout
        res_no_session = self.client.get(reverse('orders:vnpay_payment_result'))
        self.assertRedirects(res_no_session, reverse('orders:checkout'))

