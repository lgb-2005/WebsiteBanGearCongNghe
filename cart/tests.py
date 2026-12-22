from decimal import Decimal

from django.contrib.auth.models import AnonymousUser
from django.test import RequestFactory, TestCase
from django.urls import reverse

from accounts.models import User
from cart.models import CartItem
from cart.services import (
    SESSION_CART_KEY,
    add_to_cart,
    add_to_session_cart,
    build_cart_context,
    get_cart_count,
    get_cart_items,
    get_session_cart,
    merge_session_cart_to_user,
    remove_cart_item,
    remove_from_session_cart,
    save_session_cart,
    update_cart_item_quantity,
    update_session_cart_item,
)
from cart.views import _format_currency
from products.models import Brand, Category, Product


class CartServicesAndViewsTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.category = Category.objects.create(name='Chuột', slug='chuot')
        self.brand = Brand.objects.create(name='Logitech')
        self.product = Product.objects.create(
            name='Chuột G102',
            slug='chuot-g102',
            category=self.category,
            brand=self.brand,
            price=Decimal('500000'),
            discount_price=Decimal('400000'),
            stock=5,
        )
        self.product2 = Product.objects.create(
            name='Bàn phím K120',
            slug='ban-phim-k120',
            category=self.category,
            brand=self.brand,
            price=Decimal('200000'),
            stock=0,
        )
        self.user = User.objects.create_user(
            email='cartuser@example.com',
            password='password123',
            name='Cart User',
        )

    def _make_request(self, user=None):
        request = self.factory.get('/')
        request.session = self.client.session
        request.user = user or AnonymousUser()
        return request

    def test_format_currency_edge_cases(self):
        self.assertEqual(_format_currency(None), '')
        self.assertEqual(_format_currency(''), '')
        self.assertEqual(_format_currency('invalid'), '')
        self.assertEqual(_format_currency(Decimal('400000')), '400.000 đ')

    def test_session_cart_operations_and_non_dict_fallback(self):
        request = self._make_request()
        request.session[SESSION_CART_KEY] = 'invalid_format'
        self.assertEqual(get_session_cart(request), {})

        add_to_session_cart(request, self.product.id, 2)
        add_to_session_cart(request, self.product.id, 1)
        self.assertEqual(get_session_cart(request), {str(self.product.id): 3})
        self.assertEqual(get_cart_count(request), 3)

        update_session_cart_item(request, self.product.id, 4)
        self.assertEqual(get_session_cart(request)[str(self.product.id)], 4)

        update_session_cart_item(request, self.product.id, 0)
        self.assertEqual(get_session_cart(request), {})

        add_to_session_cart(request, self.product.id, 2)
        remove_from_session_cart(request, self.product.id)
        self.assertEqual(get_session_cart(request), {})

    def test_authenticated_and_guest_cart_services(self):
        guest_req = self._make_request()
        add_to_cart(guest_req, self.product, 2)
        ctx = build_cart_context(guest_req)
        self.assertEqual(ctx['total_quantity'], 2)
        self.assertEqual(ctx['subtotal'], Decimal('800000'))
        self.assertFalse(ctx['is_empty'])

        update_cart_item_quantity(guest_req, self.product, 0)
        self.assertTrue(build_cart_context(guest_req)['is_empty'])

        auth_req = self._make_request(user=self.user)
        add_to_cart(auth_req, self.product, 1)
        add_to_cart(auth_req, self.product, 2)
        item = CartItem.objects.get(user=self.user, product=self.product)
        self.assertEqual(str(item), f'3 x {self.product.name}')
        self.assertEqual(get_cart_count(auth_req), 3)

        update_cart_item_quantity(auth_req, self.product, 4)
        item.refresh_from_db()
        self.assertEqual(item.quantity, 4)

        update_cart_item_quantity(auth_req, self.product, 0)
        self.assertEqual(CartItem.objects.filter(user=self.user).count(), 0)

        add_to_cart(auth_req, self.product, 1)
        remove_cart_item(auth_req, self.product)
        self.assertEqual(get_cart_items(auth_req), [])

    def test_merge_session_cart_to_user(self):
        guest_req = self._make_request()
        merge_session_cart_to_user(guest_req)  # unauthenticated no-op

        auth_req = self._make_request(user=self.user)
        save_session_cart(auth_req, {})
        merge_session_cart_to_user(auth_req)  # empty session cart no-op

        CartItem.objects.create(user=self.user, product=self.product, quantity=1)
        save_session_cart(auth_req, {str(self.product.id): 2})
        auth_req.session.save()
        CartItem.objects.create(
            session_id=auth_req.session.session_key,
            user=None,
            product=self.product,
            quantity=3,
        )
        merge_session_cart_to_user(auth_req)

        merged_item = CartItem.objects.get(user=self.user, product=self.product)
        self.assertEqual(merged_item.quantity, 6)
        self.assertEqual(get_session_cart(auth_req), {})

    def test_cart_views_and_ajax_responses(self):
        response = self.client.get(reverse('cart:cart_detail'))
        self.assertEqual(response.status_code, 200)

        # Out of stock AJAX & normal
        ajax_headers = {'HTTP_X_REQUESTED_WITH': 'XMLHttpRequest'}
        res_oos = self.client.post(
            reverse('cart:add_to_cart'),
            {'product_id': self.product2.id, 'quantity': 1},
            **ajax_headers,
        )
        self.assertFalse(res_oos.json()['success'])

        res_oos_redirect = self.client.post(
            reverse('cart:add_to_cart'),
            {'product_id': self.product2.id, 'quantity': 'abc'},
        )
        self.assertEqual(res_oos_redirect.status_code, 302)

        # Exceed stock
        res_exceed = self.client.post(
            reverse('cart:add_to_cart'),
            {'product_id': self.product.id, 'quantity': 99},
            **ajax_headers,
        )
        self.assertFalse(res_exceed.json()['success'])

        # Valid add AJAX
        res_add = self.client.post(
            reverse('cart:add_to_cart'),
            {'product_id': self.product.id, 'quantity': 2},
            **ajax_headers,
        )
        self.assertTrue(res_add.json()['success'])
        self.assertEqual(res_add.json()['cart_count'], 2)

        # Valid add redirect_to_cart
        res_add_redir = self.client.post(
            reverse('cart:add_to_cart'),
            {'product_id': self.product.id, 'quantity': 1, 'redirect_to_cart': '1'},
        )
        self.assertRedirects(res_add_redir, reverse('cart:cart_detail'))

        # Detail with items
        res_detail = self.client.get(reverse('cart:cart_detail'))
        self.assertEqual(res_detail.status_code, 200)

        # Update cart AJAX valid, exceed stock, and remove (quantity=0)
        res_upd_exceed = self.client.post(
            reverse('cart:update_cart'),
            {'product_id': self.product.id, 'quantity': 20},
            **ajax_headers,
        )
        self.assertFalse(res_upd_exceed.json()['success'])

        res_upd_oos = self.client.post(
            reverse('cart:update_cart'),
            {'product_id': self.product2.id, 'quantity': 'invalid'},
        )
        self.assertEqual(res_upd_oos.status_code, 302)

        res_upd_valid = self.client.post(
            reverse('cart:update_cart'),
            {'product_id': self.product.id, 'quantity': 2},
            **ajax_headers,
        )
        self.assertTrue(res_upd_valid.json()['success'])
        self.assertEqual(res_upd_valid.json()['quantity'], 2)

        res_upd_normal = self.client.post(
            reverse('cart:update_cart'),
            {'product_id': self.product.id, 'quantity': 1},
        )
        self.assertRedirects(res_upd_normal, reverse('cart:cart_detail'))

        # Remove cart AJAX and normal
        res_rem_ajax = self.client.post(
            reverse('cart:remove_cart'),
            {'product_id': self.product.id},
            **ajax_headers,
        )
        self.assertTrue(res_rem_ajax.json()['removed'])

        self.client.post(reverse('cart:add_to_cart'), {'product_id': self.product.id, 'quantity': 1})
        res_rem_normal = self.client.post(
            reverse('cart:remove_cart'),
            {'product_id': self.product.id},
        )
        self.assertRedirects(res_rem_normal, reverse('cart:cart_detail'))
