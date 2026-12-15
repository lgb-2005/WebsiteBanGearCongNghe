"""Browser acceptance on an isolated Django test database.

Run: .venv/Scripts/python.exe plan_md/verify_admin_chatbot_history.py
Requires the locally installed Playwright Chromium. Never uses production data.
"""
import os
import sys
from time import perf_counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ['DJANGO_SETTINGS_MODULE'] = 'techgear.test_settings'

import django
django.setup()

from django.conf import settings
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test.runner import DiscoverRunner
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from playwright.sync_api import sync_playwright

from accounts.models import User
from chatbot.models import ChatTurnLog, Conversation, Message
from core.views import ADMIN_SESSION_KEY


class ChatbotHistoryBrowserTests(StaticLiveServerTestCase):
    def setUp(self):
        admin = User.objects.create_user(email='qa-admin@example.com', name='QA', is_staff=True)
        user = User.objects.create_user(email='qa-lan@example.com', name='Khách Lan')
        self.registered = Conversation.objects.create(user=user, title='Chuột dành cho Lan', session_id='qa-registered-session')
        Message.objects.create(conversation=self.registered, role='user', content='Tư vấn chuột')
        Message.objects.create(
            conversation=self.registered, role='assistant',
            content='<img src=x onerror="window.historyXss=true"> Lịch sử chuột',
            products=[{'name': 'Chuột lịch sử', 'final_price': 123000}],
            comparison={'products': [{'name': 'Chuột A'}, {'name': 'Chuột B'}],
                        'rows_different': [{'group_name': 'Kết nối', 'values': ['USB', 'Bluetooth']}],
                        'price_row': {'group_slug': 'price', 'group_name': 'Giá', 'values': [123000, 234000]}},
        )
        ChatTurnLog.objects.create(
            conversation=self.registered, user_message='Tư vấn chuột',
            final_answer='<img src=x onerror="window.historyXss=true"> Lịch sử chuột',
            resolved_aliases={'_ml_purchase_intent': {'available': True, 'purchase_probability_pct': 72}},
            tool_calls=[{'name': 'search_products', 'fast_path': True}], latency_ms=45,
        )
        for index in range(45):
            conv = Conversation.objects.create(session_id=f'qa-guest-{index:02}', title=f'Khách QA {index:02}')
            Message.objects.create(conversation=conv, role='user', content=f'Câu hỏi QA {index:02}')
        self.client.get('/')  # Initialize a regular Django client/session.
        session = self.client.session
        session[ADMIN_SESSION_KEY] = admin.pk
        session.save()
        self.session_key = session.session_key
        self.page_url = self.live_server_url + reverse('core:admin_chatbot_conversations')
        self.api_path = reverse('core:admin_chatbot_list_api')

    def test_long_history_payload(self):
        conv = Conversation.objects.create(session_id='qa-long-history')
        for index in range(500):
            question = f'Câu hỏi dài số {index}'
            answer = f'Câu trả lời {index}: ' + 'Sản phẩm phù hợp. ' * 20
            Message.objects.create(conversation=conv, role='user', content=question)
            Message.objects.create(conversation=conv, role='assistant', content=answer)
            ChatTurnLog.objects.create(conversation=conv, user_message=question, final_answer=answer,
                                       latency_ms=100, tool_calls=[{'name': 'search_products'}])
        started = perf_counter()
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(reverse('core:admin_chatbot_detail_api', args=[conv.pk]))
        duration = (perf_counter() - started) * 1000
        data = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(data['messages']), 1000)
        self.assertEqual(len(data['unmatched_logs']), 0)
        self.assertLessEqual(len(queries), 8)
        print(f'PAYLOAD: 500 turns / 1000 messages, {len(response.content)} bytes, {len(queries)} SQL queries, {duration:.1f} ms (one SQLite test-client sample)')

    def test_desktop_mobile_and_failures(self):
        output = ROOT / 'plan_md' / 'chatbot_history_verification'
        output.mkdir(exist_ok=True)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            context = browser.new_context(viewport={'width': 1440, 'height': 1000}, permissions=['clipboard-read', 'clipboard-write'])
            context.add_cookies([{'name': settings.SESSION_COOKIE_NAME, 'value': self.session_key, 'url': self.live_server_url}])
            page = context.new_page()
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(self.page_url)
            page.wait_for_selector('.admin-chat-item')
            page.wait_for_function("document.querySelectorAll('.admin-chat-item').length >= 20")
            self.assertEqual(page.locator('.admin-chat-item').count(), 20)
            self.assertIn('46 hội thoại', page.locator('#chatbot-list-count').inner_text())
            page.locator('#chatbot-conv-list').evaluate('(el) => el.scrollTop = el.scrollHeight')
            page.wait_for_function("document.querySelectorAll('.admin-chat-item').length >= 40")
            page.locator('#chatbot-conv-list').evaluate('(el) => el.scrollTop = el.scrollHeight')
            page.wait_for_function("document.querySelectorAll('.admin-chat-item').length === 46")
            ids = page.locator('.admin-chat-item').evaluate_all('(els) => els.map(el => el.dataset.conversationId)')
            self.assertEqual(len(ids), len(set(ids)))
            search = page.locator('#chatbot-search')
            search.fill('qa-guest-00')
            page.wait_for_function("document.querySelectorAll('.admin-chat-item').length === 1")
            self.assertIn('qa-guest-00', page.locator('.admin-chat-item').inner_text())
            search.fill('qa-lan@example.com')
            page.wait_for_function("document.querySelector('.admin-chat-item')?.textContent.includes('Khách Lan')")
            page.locator('.admin-chat-item').click()
            page.wait_for_selector('#chatbot-thread-body .admin-chat-bubble')
            self.assertEqual(page.locator('.admin-chat-bubble img').count(), 0)
            self.assertIsNone(page.evaluate('window.historyXss'))
            self.assertIn('123.000', page.locator('.admin-chat-product').inner_text())
            ai = page.locator('#chatbot-thread-body > article .admin-chat-details').filter(has=page.locator('summary', has_text='Chi tiết AI')).first
            ai.locator('summary').first.click()
            self.assertIn('72%', ai.inner_text())
            comparison = page.locator('summary', has_text='So sánh sản phẩm')
            comparison.click()
            self.assertIn('Bluetooth', page.locator('.admin-chat-compare').inner_text())
            self.assertIn(f'conv={self.registered.pk}', page.url)
            page.get_by_role('button', name='Sao chép', exact=True).click()
            page.wait_for_function("document.querySelector('#chatbot-thread-header').textContent.includes('Đã sao chép')")
            self.assertEqual(page.evaluate('navigator.clipboard.readText()'), 'qa-registered-session')
            page.screenshot(path=str(output / 'desktop.png'), full_page=True)
            page.reload()
            page.wait_for_selector('.admin-chat-product')
            page.set_viewport_size({'width': 390, 'height': 844})
            self.assertTrue(page.locator('#chatbot-back').is_visible())
            self.assertFalse(page.locator('.admin-chat-sidebar').is_visible())
            self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'), 391)
            self.assertLess(page.locator('.admin-sidebar').bounding_box()['height'], 100)
            page.screenshot(path=str(output / 'mobile.png'), full_page=True)
            page.locator('#chatbot-back').click()
            self.assertTrue(page.locator('.admin-chat-sidebar').is_visible())
            page.locator('[data-status="guest"]').click()
            page.wait_for_function("document.querySelector('#chatbot-list-count').textContent === '0 hội thoại'")
            page.locator('[data-status="all"]').click()
            page.wait_for_selector('.admin-chat-item')

            # Old list responses must not override the last search.
            def delayed_list(route):
                result = route.fetch()
                page.wait_for_timeout(400)
                route.fulfill(response=result)
            page.route('**/chatbot/api/list/**', delayed_list)
            search.fill('qa-guest-01')
            page.wait_for_timeout(350)
            search.fill('qa-guest-02')
            page.wait_for_function("document.querySelector('.admin-chat-item')?.textContent.includes('qa-guest-02')")
            page.unroute('**/chatbot/api/list/**', delayed_list)
            self.assertEqual(page.locator('.admin-chat-item').count(), 1)

            # Network failure exposes retry and does not loop-fetch.
            page.route('**/chatbot/api/list/**', lambda route: route.abort())
            page.locator('#chatbot-refresh').click()
            page.wait_for_selector('#chatbot-list-retry:not([hidden])')
            page.unroute('**/chatbot/api/list/**')
            page.locator('#chatbot-list-retry').click()
            page.wait_for_selector('.admin-chat-item')

            # A later detail selection wins over an earlier pending response.
            search.fill('qa-guest-')
            page.wait_for_function("document.querySelectorAll('.admin-chat-item').length >= 20")
            buttons = page.locator('.admin-chat-item')
            first_id = buttons.nth(0).get_attribute('data-conversation-id')
            second_id = buttons.nth(1).get_attribute('data-conversation-id')
            def delayed_detail(route):
                result = route.fetch()
                page.wait_for_timeout(400)
                route.fulfill(response=result)
            page.route(f'**/chatbot/api/{first_id}/', delayed_detail)
            buttons.nth(0).click()
            # On mobile the thread hides the list; return to select another item.
            page.locator('#chatbot-back').click()
            buttons.nth(1).click()
            page.wait_for_function('(id) => document.querySelector("#chatbot-thread-header").textContent.includes("#" + id + " ·")', arg=second_id)
            page.wait_for_timeout(500)
            self.assertIn(f'#{second_id} ·', page.locator('#chatbot-thread-header').inner_text())
            page.unroute(f'**/chatbot/api/{first_id}/', delayed_detail)
            page.locator('#chatbot-back').click()

            # Tablet and other admin pages retain their intended layouts.
            page.set_viewport_size({'width': 820, 'height': 1180})
            self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'), 821)
            page.screenshot(path=str(output / 'tablet.png'), full_page=True)
            other = context.new_page()
            other.set_viewport_size({'width': 390, 'height': 844})
            for name in ('core:admin_reviews', 'core:admin_orders'):
                response = other.goto(self.live_server_url + reverse(name))
                self.assertEqual(response.status, 200)
                self.assertEqual(other.locator('.admin-chat-page').count(), 0)
                self.assertEqual(other.locator('.admin-nav-menu').evaluate('(el) => getComputedStyle(el).flexDirection'), 'column')
            other.close()

            # Real redirect after removing the dashboard session.
            context.clear_cookies()
            page.locator('#chatbot-refresh').click()
            page.wait_for_selector('#chatbot-login:not([hidden])')
            self.assertIn('hết hạn', page.locator('#chatbot-list-state').inner_text())
            self.assertEqual(errors, [])
            print('BROWSER: infinite scroll 20/40/46, search, filters, XSS, products, comparison, AI, clipboard, URL reload, mobile/tablet, stale list/detail, retry, session expiry, reviews/orders PASS')
            browser.close()


if __name__ == '__main__':
    runner = DiscoverRunner(verbosity=2, interactive=False)
    failures = runner.run_tests(['__main__.ChatbotHistoryBrowserTests'])
    sys.exit(bool(failures))
