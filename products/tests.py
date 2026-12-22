from decimal import Decimal

from django.core.paginator import Paginator
from django.test import RequestFactory, TestCase
from django.urls import reverse

from accounts.models import User
from orders.models import Customer, Order, OrderItem
from products.forms import (
    AttributeGroupForm,
    AttributeValueForm,
    BrandForm,
    CategoryForm,
    ProductAdminForm,
)
from products.models import (
    AttributeGroup,
    AttributeValue,
    Brand,
    Category,
    Favorite,
    Product,
    ProductAttribute,
    ProductReview,
)
from products.serializers import ProductSerializer
from products.templatetags.product_extras import strip_html
from products.views import (
    _apply_listing_sorting,
    _apply_price_filters,
    _apply_search_query,
    _format_currency,
    _get_sort_label,
    _pagination_window,
    _parse_brand_param,
    _parse_product_information,
    _resolve_image_url,
)


class ProductsModelsFormsViewsTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.user = User.objects.create_user(
            email='produser@example.com',
            password='password123',
            name='Product Tester',
        )
        self.parent_cat = Category.objects.create(name='Phụ kiện')
        self.cat = Category.objects.create(name='Chuột Gaming', parent=self.parent_cat)
        self.brand = Brand.objects.create(name='Logitech')

        self.group = AttributeGroup.objects.create(
            name='Kết nối',
            slug='ket-noi',
            filter_type=AttributeGroup.FILTER_TYPE_SELECT,
            data_type=AttributeGroup.DATA_TYPE_TEXT,
        )
        self.group.categories.add(self.cat)
        self.val1 = AttributeValue.objects.create(group=self.group, value='Wireless')
        self.val2 = AttributeValue.objects.create(group=self.group, value='Bluetooth')

        self.product = Product.objects.create(
            name='Logitech G Pro X',
            slug='logitech-g-pro-x',
            category=self.cat,
            brand=self.brand,
            price=Decimal('3000000'),
            discount_price=Decimal('2500000'),
            stock=10,
            image_url='https://example.com/mouse.jpg',
            product_information='DPI: 25600\nPin: 70 giờ',
        )
        ProductAttribute.objects.create(
            product=self.product,
            attribute_value=self.val1,
            custom_value='Lightspeed Wireless',
        )
        self.product2 = Product.objects.create(
            name='Logitech G102',
            slug='logitech-g102',
            category=self.cat,
            brand=self.brand,
            price=Decimal('500000'),
            stock=5,
        )

    def test_models_methods_and_templatetags(self):
        self.assertEqual(strip_html('<p>Hello &nbsp; World</p>'), 'HelloWorld')
        self.assertEqual(strip_html(''), '')

        # Category duplicate slug auto-increment
        dup_cat = Category.objects.create(name='Chuột Gaming')
        self.assertTrue(dup_cat.slug.startswith('chuot-gaming-'))
        self.assertEqual(str(dup_cat), 'Chuột Gaming')
        self.assertEqual(str(self.brand), 'Logitech')

        # AttributeGroup & AttributeValue methods
        self.assertEqual(AttributeGroup.get_filter_groups_for_category(None).count(), 0)
        self.assertEqual(AttributeGroup.get_filter_groups_for_category(self.cat).count(), 1)
        self.assertEqual(self.group.used_by_products_count, 1)
        self.assertTrue(self.group.has_product_usage())
        self.assertEqual(str(self.group), 'Kết nối')

        dup_val = AttributeValue.objects.create(group=self.group, value='Wireless 2', slug='')
        self.assertEqual(self.val1.usage_count, 1)
        self.assertTrue(self.val1.has_product_usage())
        self.assertEqual(str(self.val1), 'Kết nối: Wireless')
        dup_val.deactivate()
        self.assertFalse(dup_val.is_active)

        pa = self.product.attributes.first()
        self.assertEqual(pa.resolved_value, 'Lightspeed Wireless')
        self.assertIn('Logitech G Pro X', str(pa))

        # Product properties & soft_delete / restore
        self.assertEqual(self.product.main_image, 'https://example.com/mouse.jpg')
        self.assertEqual(self.product.image_urls, ['https://example.com/mouse.jpg'])
        self.assertEqual(self.product.discount_percent, 16)
        self.assertEqual(self.product2.discount_percent, 0)

        self.product2.soft_delete()
        self.assertFalse(self.product2.is_active)
        self.product2.restore()
        self.assertTrue(self.product2.is_active)

        # ProductQuerySet filter_by_attributes
        qs = Product.objects.filter_by_attributes(**{'ket-noi': ['wireless'], 'empty': None, 'blank': ''})
        self.assertIn(self.product, qs)
        qs_single = Product.objects.filter_by_attributes(**{'ket-noi': 'wireless'})
        self.assertIn(self.product, qs_single)

        # ProductSerializer
        req = self.factory.get('/')
        ser = ProductSerializer(self.product, request=req).data()
        self.assertEqual(ser['slug'], 'logitech-g-pro-x')
        ser_no_req = ProductSerializer(self.product).data()
        self.assertIn('3000000', ser_no_req['price'])

    def test_forms_validation_and_saving(self):
        # BrandForm
        bf_dup = BrandForm(data={'name': 'logitech'})
        self.assertFalse(bf_dup.is_valid())
        bf_edit = BrandForm(data={'name': 'Logitech'}, instance=self.brand)
        self.assertTrue(bf_edit.is_valid())

        # CategoryForm
        cf_dup = CategoryForm(data={'name': 'Chuột Gaming', 'slug': '', 'parent': self.parent_cat.id})
        self.assertFalse(cf_dup.is_valid())
        cf_slug_dup = CategoryForm(data={'name': 'Khác', 'slug': self.cat.slug, 'parent': ''})
        self.assertFalse(cf_slug_dup.is_valid())
        cf_valid = CategoryForm(data={'name': 'Bàn phím cơ', 'slug': '', 'parent': self.parent_cat.id}, instance=Category())
        self.assertTrue(cf_valid.is_valid())

        # AttributeGroupForm
        ag_dup = AttributeGroupForm(data={
            'name': 'Kết nối',
            'slug': 'ket-noi',
            'filter_type': 'checkbox',
            'data_type': 'text',
            'display_order': 1,
        })
        self.assertFalse(ag_dup.is_valid())
        ag_bad_slug = AttributeGroupForm(data={
            'name': 'Mới',
            'slug': '---',
            'filter_type': 'checkbox',
            'data_type': 'text',
            'display_order': 1,
        })
        self.assertFalse(ag_bad_slug.is_valid())

        # AttributeValueForm
        av_bad = AttributeValueForm(data={
            'group': self.group.id,
            'value': 'wireless',
            'slug': 'wireless',
            'display_order': 0,
            'hex_color': '12345',
        })
        self.assertFalse(av_bad.is_valid())

        av_bad_hex = AttributeValueForm(data={
            'group': self.group.id,
            'value': 'Màu Đỏ',
            'slug': 'mau-do',
            'display_order': 0,
            'hex_color': '#GGGGGG',
        })
        self.assertFalse(av_bad_hex.is_valid())

        av_ok = AttributeValueForm(data={
            'group': self.group.id,
            'value': 'type-c',
            'slug': '',
            'display_order': 2,
            'is_active': True,
            'hex_color': '#FF00AA',
        })
        self.assertTrue(av_ok.is_valid())

        # ProductAdminForm
        pf_bad = ProductAdminForm(data={
            'name': 'SP Lỗi',
            'slug': 'logitech-g-pro-x',
            'price': '1.000.000',
            'discount_price': '2.000.000',
            'stock': 5,
            'category': self.cat.id,
            'product_information': 'Dòng lỗi không có dấu hai chấm',
        })
        self.assertFalse(pf_bad.is_valid())

        pf_valid = ProductAdminForm(
            data={
                'name': 'Chuột Mới',
                'slug': 'chuot-moi',
                'description': '<p>Mô tả</p><script>alert(1)</script>',
                'product_information': 'Cảm biến: Hero 2\nTrọng lượng: 60g',
                'price': '2.000.000 VNĐ',
                'discount_price': '1.800.000',
                'stock': 12,
                'brand': self.brand.id,
                'category': self.cat.id,
                f'attr_{self.group.slug}': [self.val2.id],
                f'custom_attr_{self.group.slug}': 'dongle 2.4ghz',
            },
            instance=self.product,
        )
        self.assertTrue(pf_valid.is_valid(), pf_valid.errors)
        saved_prod = pf_valid.save()
        self.assertEqual(saved_prod.price, Decimal('2000000'))
        self.assertNotIn('<script>', saved_prod.description)

    def test_views_helpers_and_endpoints(self):
        from django.db.models.functions import Coalesce
        # View helpers
        paginator = Paginator(list(range(100)), 5)
        page10 = paginator.page(10)
        self.assertIn(None, _pagination_window(page10))
        self.assertEqual(_format_currency(None), '')
        self.assertEqual(_format_currency('bad'), '')
        self.assertEqual(_resolve_image_url(''), '')
        self.assertEqual(_get_sort_label('featured'), 'Nổi bật')
        self.assertEqual(len(_parse_product_information('A: 1\nInvalid\nB: 2')), 2)

        req = self.factory.get('/?brand=1,invalid,2')
        self.assertEqual(_parse_brand_param(req), [1, 2])

        base_qs = Product.objects.annotate(effective_price=Coalesce('discount_price', 'price'))
        for s in ('featured', 'name-asc', 'name-desc', 'price-asc', 'price-desc', 'other'):
            _apply_listing_sorting(base_qs, s)
        self.assertEqual(_apply_search_query(Product.objects.all(), '   ').count(), 0)
        _apply_price_filters(base_qs, '100000', '5000000')

        # Category & Search & Detail views
        res_cat = self.client.get(
            reverse('products:category_products', args=[self.cat.slug]),
            {'sort': 'price-asc', 'price_min': '100000', 'price_max': '5000000', 'ket-noi': 'wireless', 'brand': str(self.brand.id), 'page': 'invalid'},
        )
        self.assertEqual(res_cat.status_code, 200)

        res_search = self.client.get(
            reverse('products:search_products'),
            {'q': 'Logitech', 'sort': 'price-desc', 'ket-noi': 'wireless', 'brand': str(self.brand.id)},
        )
        self.assertEqual(res_search.status_code, 200)

        res_search_empty = self.client.get(reverse('products:search_products'), {'q': '   ', 'page': 'abc'})
        self.assertEqual(res_search_empty.status_code, 200)

        res_detail = self.client.get(reverse('products:product_detail', args=[self.product.slug]))
        self.assertEqual(res_detail.status_code, 200)

        # Brand CRUD CBVs & product_create_api
        self.assertEqual(self.client.get(reverse('products:brand_list')).status_code, 200)
        self.assertEqual(self.client.post(reverse('products:brand_create'), {'name': 'SteelSeries'}).status_code, 302)
        ss = Brand.objects.get(name='SteelSeries')
        self.assertEqual(self.client.post(reverse('products:brand_update', args=[ss.id]), {'name': 'SteelSeries Pro'}).status_code, 302)
        self.assertEqual(self.client.post(reverse('products:brand_delete', args=[ss.id])).status_code, 302)

        res_api_bad = self.client.post(reverse('products:product_create_api'), {})
        self.assertEqual(res_api_bad.status_code, 400)
        res_api_ok = self.client.post(reverse('products:product_create_api'), {
            'name': 'API Product',
            'slug': 'api-product',
            'price': '500000',
            'stock': 3,
            'category': self.cat.id,
        })
        self.assertEqual(res_api_ok.status_code, 201)

        # Favorites & Reviews
        self.client.force_login(self.user)
        res_fav_ajax = self.client.post(
            reverse('products:toggle_favorite', args=[self.product.slug]),
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertTrue(res_fav_ajax.json()['is_favorited'])
        self.assertEqual(self.client.get(reverse('products:favorite_list')).status_code, 200)
        self.client.post(reverse('products:toggle_favorite', args=[self.product.slug]))
        self.assertFalse(Favorite.objects.filter(user=self.user, product=self.product).exists())

        # Review before purchase -> ignored
        self.client.post(reverse('products:add_review', args=[self.product.slug]), {'rating': 5, 'comment': 'Good'})
        self.assertEqual(ProductReview.objects.count(), 0)

        # Complete order then review
        cust = Customer.objects.create(user=self.user, email=self.user.email)
        order = Order.objects.create(
            order_code='DHREV01',
            customer=cust,
            receiver_name='Tester',
            receiver_phone='0900000000',
            shipping_address='HCM',
            total_price=Decimal('2500000'),
            payment_method='cod',
            status='completed',
        )
        OrderItem.objects.create(order=order, product=self.product, quantity=1, price=Decimal('2500000'))

        self.client.post(reverse('products:add_review', args=[self.product.slug]), {'rating': 5, 'comment': 'Tuyệt vời'})
        self.assertEqual(ProductReview.objects.count(), 1)
        self.assertEqual(self.client.get(reverse('products:product_detail', args=[self.product.slug])).status_code, 200)

        res_rev_json = self.client.get(reverse('products:product_reviews_json', args=[self.product.slug]), {'offset': 'bad'})
        self.assertEqual(res_rev_json.status_code, 200)
        self.assertEqual(len(res_rev_json.json()['reviews']), 1)


class ProductSearchImprovementTests(TestCase):
    def setUp(self):
        self.cat_mouse = Category.objects.create(name='Chuột', slug='chuot-test')
        self.cat_kb = Category.objects.create(name='Bàn phím', slug='ban-phim-test')
        self.brand_logi = Brand.objects.create(name='Logitech')
        self.brand_razer = Brand.objects.create(name='Razer')
        self.brand_aula = Brand.objects.create(name='AULA')

        self.logi_kb = Product.objects.create(
            name='Bàn phím gaming Logitech G512 X',
            slug='bp-logi-g512-x',
            price=Decimal('2500000'),
            stock=5,
            category=self.cat_kb,
            brand=self.brand_logi,
        )
        self.logi_mouse_wired = Product.objects.create(
            name='Chuột Logitech G102 LightSync Black',
            slug='chuot-logi-g102',
            price=Decimal('450000'),
            stock=10,
            category=self.cat_mouse,
            brand=self.brand_logi,
        )
        self.logi_mouse_wireless = Product.objects.create(
            name='Chuột Logitech G Pro 2 Lightspeed Wireless',
            slug='chuot-logi-gpro-2',
            price=Decimal('3200000'),
            stock=8,
            category=self.cat_mouse,
            brand=self.brand_logi,
        )
        self.logi_mouse_no_prefix = Product.objects.create(
            name='Logitech Pro X2 Superstrike Lightspeed',
            slug='logi-pro-x2-superstrike',
            price=Decimal('3800000'),
            stock=4,
            category=self.cat_mouse,
            brand=self.brand_logi,
        )
        self.razer_viper_black = Product.objects.create(
            name='Chuột Razer Không dây Viper V4 Pro Đen',
            slug='chuot-razer-viper-v4-pro-den',
            price=Decimal('4200000'),
            stock=3,
            category=self.cat_mouse,
            brand=self.brand_razer,
        )
        self.razer_viper_white = Product.objects.create(
            name='Chuột Razer Không dây Viper V4 Pro Trắng',
            slug='chuot-razer-viper-v4-pro-trang',
            price=Decimal('4200000'),
            stock=3,
            category=self.cat_mouse,
            brand=self.brand_razer,
        )
        self.aula_kb_noise = Product.objects.create(
            name='Bàn phím AULA F108 Pro Đen',
            slug='bp-aula-f108-pro-den',
            price=Decimal('1500000'),
            stock=7,
            category=self.cat_kb,
            brand=self.brand_aula,
        )

    def test_search_chuot_logitech_excludes_keyboards_and_includes_category_match(self):
        qs = _apply_listing_sorting(
            _apply_search_query(Product.objects.filter(is_active=True), 'chuột logitech'),
            'relevance',
        )
        names = list(qs.values_list('name', flat=True))
        self.assertNotIn(self.logi_kb.name, names)
        self.assertIn(self.logi_mouse_wired.name, names)
        self.assertIn(self.logi_mouse_wireless.name, names)
        self.assertIn(self.logi_mouse_no_prefix.name, names)

    def test_search_viper_v4_pro_den_ranks_first(self):
        qs = _apply_listing_sorting(
            _apply_search_query(
                Product.objects.filter(is_active=True),
                'Chuột Razer Không dây Viper V4 Pro Đen',
            ),
            'relevance',
        )
        names = list(qs.values_list('name', flat=True))
        self.assertEqual(names, [self.razer_viper_black.name])

    def test_search_synonym_khong_day_matches_wireless(self):
        qs = _apply_listing_sorting(
            _apply_search_query(
                Product.objects.filter(is_active=True),
                'chuột logitech không dây',
            ),
            'relevance',
        )
        names = list(qs.values_list('name', flat=True))
        self.assertIn(self.logi_mouse_wireless.name, names)
        self.assertNotIn(self.logi_mouse_wired.name, names)

    def test_search_unaccented_d_for_vietnamese_d(self):
        qs = _apply_listing_sorting(
            _apply_search_query(
                Product.objects.filter(is_active=True),
                'chuot razer khong day viper v4 pro den',
            ),
            'relevance',
        )
        names = list(qs.values_list('name', flat=True))
        self.assertEqual(names[0], self.razer_viper_black.name)

    def test_search_tier2_fallback_with_extra_unknown_term(self):
        qs = _apply_listing_sorting(
            _apply_search_query(
                Product.objects.filter(is_active=True),
                'chuột razer viper v4 pro bluetooth',
            ),
            'relevance',
        )
        names = list(qs.values_list('name', flat=True))
        self.assertIn(self.razer_viper_black.name, names)
        self.assertNotIn(self.aula_kb_noise.name, names)

    def test_listing_sorting_relevance_safe_without_annotation(self):
        qs = _apply_listing_sorting(Product.objects.filter(is_active=True), 'relevance')
        self.assertGreater(qs.count(), 0)

    def test_search_token_limit_and_signals(self):
        long_query = ' '.join([f'word{i}' for i in range(15)] + ['razer', 'viper', 'v4', 'pro'])
        qs = _apply_search_query(Product.objects.filter(is_active=True), long_query)
        self.assertEqual(qs.count(), 0)

        self.brand_razer.name = 'Razer Gear'
        self.brand_razer.save()
        self.razer_viper_black.refresh_from_db()
        self.assertIn('razer gear', self.razer_viper_black.search_text)

        Product.objects.filter(pk=self.razer_viper_black.pk).update(search_text='stale')
        self.razer_viper_black.refresh_from_db()
        self.razer_viper_black.view_count += 1
        self.razer_viper_black.save(update_fields=['view_count'])
        self.razer_viper_black.refresh_from_db()
        self.assertEqual(self.razer_viper_black.search_text, 'stale')

