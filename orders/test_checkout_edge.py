"""Ca âm / ca biên của nghiệp vụ đặt hàng (TC-ORD-*)."""

from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from cart.models import CartItem
from orders.models import Order, OrderItem
from orders.services import delete_pending_vnpay_order
from products.models import Brand, Category, Product

VALID_FORM = {
    'full_name': 'Khách Test',
    'phone': '0988777666',
    'email': 'khach@example.com',
    'province_code': '79',
    'province_name': 'TP.HCM',
    'ward_code': '001',
    'ward_name': 'Phường 1',
    'street_address': '123 Lê Lợi',
    'payment_method': 'cod',
}


class CheckoutEdgeCaseTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name='Chuột', slug='chuot-edge')
        self.brand = Brand.objects.create(name='EdgeBrand')
        self.product = Product.objects.create(
            name='Chuột Edge', slug='chuot-edge-1', category=self.category, brand=self.brand,
            price=Decimal('1000000'), discount_price=Decimal('900000'), stock=3,
        )
        self.url = reverse('orders:place_order')

    def _guest_cart(self, qty, product=None):
        product = product or self.product
        session = self.client.session
        session['cart'] = {str(product.id): qty}
        session.save()

    def _post(self, **overrides):
        data = {**VALID_FORM, **overrides}
        data = {k: v for k, v in data.items() if v is not None}
        with patch('orders.email._send_in_background'):
            return self.client.post(self.url, data)

    # ---- biên tồn kho
    def test_quantity_equal_to_stock_succeeds_and_stock_becomes_zero(self):
        self._guest_cart(3)
        data = self._post().json()
        self.assertTrue(data['success'])
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 0)

    def test_quantity_exceeding_stock_by_one_is_rejected_and_no_order_created(self):
        self._guest_cart(4)
        data = self._post().json()
        self.assertFalse(data['success'])
        self.assertIn('chỉ còn 3', data['message'])
        self.assertEqual(Order.objects.count(), 0)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 3)

    def test_out_of_stock_product_is_rejected(self):
        self.product.stock = 0
        self.product.save()
        self._guest_cart(1)
        self.assertFalse(self._post().json()['success'])
        self.assertEqual(Order.objects.count(), 0)

    def test_second_order_cannot_oversell_last_unit(self):
        self._guest_cart(3)
        self.assertTrue(self._post().json()['success'])
        self._guest_cart(1)
        self.assertFalse(self._post().json()['success'])

    # ---- giá & tổng tiền
    def test_total_uses_discount_price_and_item_price_is_snapshotted(self):
        self._guest_cart(2)
        order = Order.objects.get(order_code=self._post().json()['order_code'])
        self.assertEqual(order.total_price, Decimal('1800000'))
        self.product.price = Decimal('5')
        self.product.discount_price = None
        self.product.save()
        self.assertEqual(OrderItem.objects.get(order=order).price, Decimal('900000'))

    # ---- dữ liệu đầu vào
    def test_each_required_field_missing_is_rejected(self):
        self._guest_cart(1)
        for field in ('full_name', 'phone', 'email', 'province_code', 'ward_code', 'street_address'):
            with self.subTest(field=field):
                data = self._post(**{field: ''}).json()
                self.assertFalse(data['success'])
        self.assertEqual(Order.objects.count(), 0)

    def test_whitespace_only_required_field_is_rejected(self):
        self._guest_cart(1)
        for field in ('full_name', 'phone', 'street_address'):
            with self.subTest(field=field):
                self.assertFalse(self._post(**{field: '   '}).json()['success'])
        self.assertEqual(Order.objects.count(), 0)

    def test_malformed_phone_or_email_is_rejected(self):
        self._guest_cart(1)
        for field, value in (('phone', 'abc'), ('phone', '123'), ('email', 'not-an-email')):
            with self.subTest(field=field, value=value):
                self.assertFalse(self._post(**{field: value}).json()['success'])
        self.assertEqual(Order.objects.count(), 0)

    def test_missing_ward_or_province_name_does_not_crash(self):
        self._guest_cart(1)
        res = self._post(ward_name=None)
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.json()['success'])
        res = self._post(province_name=None)
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.json()['success'])

    def test_empty_cart_is_rejected(self):
        data = self._post().json()
        self.assertFalse(data['success'])
        self.assertEqual(data['message'], 'Giỏ hàng đang trống')

    def test_unknown_payment_method_falls_back_to_cod(self):
        self._guest_cart(1)
        order = Order.objects.get(order_code=self._post(payment_method='bitcoin').json()['order_code'])
        self.assertEqual(order.payment_method, 'cod')

    def test_script_injection_in_address_is_stored_verbatim_and_escaped_in_detail(self):
        user = User.objects.create_user(email='xss@example.com', password='pw12345678', name='X', phone='0911000111')
        self.client.force_login(user)
        CartItem.objects.create(user=user, product=self.product, quantity=1)
        payload = '<script>alert(1)</script>'
        data = self._post(street_address=payload, email='xss@example.com').json()
        self.assertTrue(data['success'])
        res = self.client.get(reverse('orders:order_detail', args=[data['order_code']]))
        self.assertNotIn(payload, res.content.decode())

    # ---- sau khi đặt hàng
    def test_guest_cart_is_cleared_after_cod_order(self):
        self._guest_cart(1)
        self._post()
        self.assertFalse(self.client.session.get('cart'))

    def test_authenticated_cart_is_cleared_after_cod_order(self):
        user = User.objects.create_user(email='clear@example.com', password='pw12345678', name='C', phone='0911000222')
        self.client.force_login(user)
        CartItem.objects.create(user=user, product=self.product, quantity=1)
        self.assertTrue(self._post(email='clear@example.com').json()['success'])
        self.assertFalse(CartItem.objects.filter(user=user).exists())

    def test_failed_order_keeps_cart_intact(self):
        self._guest_cart(10)
        self._post()
        self.assertEqual(self.client.session['cart'], {str(self.product.id): 10})

    # ---- phương thức HTTP & phân quyền
    def test_place_order_rejects_get(self):
        self.assertEqual(self.client.get(self.url).status_code, 405)

    def test_order_detail_requires_login(self):
        res = self.client.get(reverse('orders:order_detail', args=['DHX']))
        self.assertEqual(res.status_code, 302)

    def test_user_cannot_view_another_users_order(self):
        self._guest_cart(1)
        owner = User.objects.create_user(email='own@example.com', password='pw12345678', name='O', phone='0911000333')
        other = User.objects.create_user(email='oth@example.com', password='pw12345678', name='T', phone='0911000444')
        self.client.force_login(owner)
        CartItem.objects.create(user=owner, product=self.product, quantity=1)
        code = self._post(email='own@example.com').json()['order_code']
        self.client.force_login(other)
        self.assertEqual(self.client.get(reverse('orders:order_detail', args=[code])).status_code, 404)

    # ---- VNPay: hoàn tồn kho khi huỷ đơn chờ thanh toán
    def test_cancelling_pending_vnpay_order_restores_stock(self):
        self._guest_cart(2)
        with patch('orders.views.build_vnpay_payment_url', side_effect=RuntimeError('gateway down')):
            data = self._post(payment_method='vnpay').json()
        self.assertFalse(data['success'])
        self.assertEqual(Order.objects.count(), 0)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 3)

    def test_delete_pending_vnpay_order_is_noop_for_paid_order(self):
        order = Order.objects.create(
            order_code='DHPAID1', receiver_name='A', receiver_phone='0900000000', shipping_address='HCM',
            total_price=Decimal('1'), payment_method='vnpay', payment_status='paid',
        )
        delete_pending_vnpay_order(order.id)
        self.assertTrue(Order.objects.filter(pk=order.pk).exists())


import hashlib
import hmac
import unittest
import urllib.parse

from django.test import override_settings


@override_settings(VNPAY_HASH_SECRET='test-vnpay-secret')
class AbandonedVNPayOrderTests(TestCase):
    """DEF-005 (Open): thanh toán VNPay bị huỷ/thất bại không hoàn lại tồn kho."""

    def setUp(self):
        category = Category.objects.create(name='Chuột', slug='chuot-vnp')
        self.product = Product.objects.create(
            name='Chuột VNP', slug='chuot-vnp-1', category=category, price=Decimal('100000'), stock=1)
        self.order = Order.objects.create(
            order_code='DHVNPFAIL01', receiver_name='A', receiver_phone='0900000000', shipping_address='HCM',
            total_price=Decimal('200000'), payment_method='vnpay', payment_status='pending')
        OrderItem.objects.create(order=self.order, product=self.product, quantity=2, price=Decimal('100000'))

    def _failed_return(self):
        params = {'vnp_Amount': '20000000', 'vnp_ResponseCode': '24', 'vnp_TmnCode': 'T',
                  'vnp_TxnRef': self.order.order_code, 'vnp_Version': '2.1.0'}
        qs = urllib.parse.urlencode(sorted(params.items()))
        params['vnp_SecureHash'] = hmac.new(b'test-vnpay-secret', qs.encode(), hashlib.sha512).hexdigest()
        return self.client.get(reverse('orders:vnpay_return'), params)

    @unittest.expectedFailure
    def test_user_cancelled_vnpay_payment_releases_reserved_stock(self):
        self._failed_return()
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 3)

    def test_user_cancelled_vnpay_payment_never_marks_order_paid(self):
        self._failed_return()
        self.order.refresh_from_db()
        self.assertEqual(self.order.payment_status, 'pending')
