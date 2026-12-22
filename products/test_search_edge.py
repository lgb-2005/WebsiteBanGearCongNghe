"""Ca âm / ca biên của nghiệp vụ tìm kiếm sản phẩm (TC-SRCH-*)."""

import time
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from products.models import Brand, Category, Product
from products.search import MAX_SEARCH_TERMS, apply_product_search, normalize_search_text, tokenize_search_query


class SearchUnitTests(TestCase):
    def test_normalize_removes_accents_and_handles_d_bar(self):
        self.assertEqual(normalize_search_text('  Bàn   PHÍM Đẹp '), 'ban phim dep')

    def test_normalize_empty_inputs(self):
        for value in (None, '', '   '):
            self.assertEqual(normalize_search_text(value), '')

    def test_tokenize_empty_and_whitespace(self):
        for value in (None, '', '    ', '\t\n'):
            self.assertEqual(tokenize_search_query(value), ('', []))

    def test_tokenize_keeps_compound_phrases_together(self):
        _, terms = tokenize_search_query('chuột không dây logitech')
        self.assertIn('không dây', terms)

    def test_tokenize_dedupes_and_caps_term_count(self):
        _, terms = tokenize_search_query('a a b b')
        self.assertEqual(terms, ['a', 'b'])
        _, terms = tokenize_search_query(' '.join(f't{i}' for i in range(MAX_SEARCH_TERMS + 5)))
        self.assertEqual(len(terms), MAX_SEARCH_TERMS)


class SearchIntegrationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        mouse = Category.objects.create(name='Chuột', slug='chuot-s')
        keyboard = Category.objects.create(name='Bàn phím', slug='ban-phim-s')
        logi = Brand.objects.create(name='Logitech')
        razer = Brand.objects.create(name='Razer')
        mk = lambda **kw: Product.objects.create(stock=5, **kw)
        cls.g102 = mk(name='Chuột Logitech G102', slug='g102', category=mouse, brand=logi, price=Decimal('400000'),
                      product_code='G102-BLK')
        cls.viper = mk(name='Chuột Razer Viper không dây', slug='viper', category=mouse, brand=razer,
                       price=Decimal('2000000'), product_code='RZ-VIPER')
        cls.kb = mk(name='Bàn phím cơ Razer BlackWidow', slug='blackwidow', category=keyboard, brand=razer,
                    price=Decimal('3000000'), product_code='RZ-BW')
        cls.hidden = mk(name='Chuột Ẩn Logitech', slug='hidden', category=mouse, brand=logi, price=Decimal('1'),
                        is_active=False)
        cls.url = reverse('products:search_products') if _has_url('products:search_products') else '/search/'

    def _names(self, q, **params):
        res = self.client.get(self.url, {'q': q, **params})
        self.assertEqual(res.status_code, 200)
        return res, res.context

    def _qs(self, q):
        return list(apply_product_search(Product.objects.filter(is_active=True), q, use_search_text=True))

    def test_match_by_name_brand_category_and_code(self):
        self.assertIn(self.g102, self._qs('g102'))
        self.assertIn(self.g102, self._qs('logitech'))
        self.assertIn(self.g102, self._qs('G102-BLK'))
        self.assertIn(self.kb, self._qs('bàn phím'))

    def test_accent_insensitive_when_search_text_populated(self):
        self.viper.search_text = normalize_search_text(self.viper.name)
        self.viper.save()
        self.assertIn(self.viper, self._qs('chuot khong day'))

    def test_synonym_wireless_matches_khong_day(self):
        self.assertIn(self.viper, self._qs('wireless'))

    def test_case_insensitive(self):
        self.assertEqual(self._qs('LOGITECH'), self._qs('logitech'))

    def test_no_result_for_unknown_term(self):
        self.assertEqual(self._qs('zzzzqqqq'), [])

    def test_empty_and_blank_query_return_nothing(self):
        for q in ('', '   ', None):
            self.assertEqual(list(apply_product_search(Product.objects.all(), q)), [])

    def test_exact_name_ranks_first(self):
        results = sorted(self._qs('Chuột Logitech G102'), key=lambda p: -p.relevance_score)
        self.assertEqual(results[0], self.g102)

    def test_two_tier_fallback_returns_partial_matches(self):
        # "razer" khớp, "xyz" không khớp: tầng 1 rỗng -> tầng 2 cần >= 1/2 từ khớp
        results = self._qs('razer xyz')
        self.assertIn(self.viper, results)

    def test_special_characters_do_not_break_query(self):
        for q in ("'; DROP TABLE products_product;--", '%', '_', '\\', '"', '<script>alert(1)</script>', '😀', '\x00'):
            with self.subTest(q=q):
                res = self.client.get(self.url, {'q': q})
                self.assertEqual(res.status_code, 200)
        self.assertTrue(Product.objects.exists())

    def test_xss_payload_is_escaped_in_page(self):
        payload = '<script>alert(1)</script>'
        res = self.client.get(self.url, {'q': payload})
        self.assertNotIn(payload, res.content.decode())

    def test_very_long_query_does_not_crash(self):
        self.assertEqual(self.client.get(self.url, {'q': 'chuột ' * 2000}).status_code, 200)

    def test_inactive_product_is_never_returned(self):
        res, ctx = self._names('Ẩn Logitech')
        self.assertNotIn('/products/hidden/', res.content.decode())
        self.assertNotIn('Chuột Ẩn Logitech', res.content.decode())

    def test_price_filter_boundaries_are_inclusive(self):
        res, _ = self._names('chuột', price_min='400000', price_max='400000')
        body = res.content.decode()
        self.assertIn('g102', body)
        self.assertNotIn('viper', body)

    def test_price_filter_garbage_and_inverted_range_do_not_crash(self):
        for params in ({'price_min': 'abc'}, {'price_max': '-5'}, {'price_min': '9', 'price_max': '1'}):
            with self.subTest(params=params):
                self.assertEqual(self.client.get(self.url, {'q': 'chuột', **params}).status_code, 200)

    def test_invalid_pagination_does_not_crash(self):
        for page in ('0', '-1', 'abc', '9999'):
            with self.subTest(page=page):
                self.assertEqual(self.client.get(self.url, {'q': 'chuột', 'page': page}).status_code, 200)

    def test_search_latency_with_1000_products_under_one_second(self):
        cat = Category.objects.get(slug='chuot-s')
        Product.objects.bulk_create([
            Product(name=f'Chuột Bulk {i}', slug=f'bulk-{i}', product_code=f'BULK-{i}', category=cat, price=Decimal('100000'), stock=1)
            for i in range(1000)
        ])
        start = time.perf_counter()
        res = self.client.get(self.url, {'q': 'chuột bulk'})
        elapsed = time.perf_counter() - start
        self.assertEqual(res.status_code, 200)
        self.assertLess(elapsed, 1.0)


def _has_url(name):
    try:
        reverse(name)
        return True
    except Exception:
        return False
