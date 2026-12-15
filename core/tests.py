from unittest.mock import patch

from django.db import connection
from django.test import Client, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from chatbot.models import ChatTurnLog, Conversation, Message
from orders.models import Customer
from core.views import ADMIN_SESSION_KEY, _chatbot_detail_data, _chatbot_list_data


class AdminChatbotHistoryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user(email='admin@example.com', name='Admin', is_staff=True)
        cls.user = User.objects.create_user(email='lan@example.com', name='Nguyễn Lan')
        cls.customer = Customer.objects.create(pk=101, user=cls.user, full_name='Lan')
        cls.registered = Conversation.objects.create(user=cls.user, title='Chuột gaming')
        cls.question = Message.objects.create(conversation=cls.registered, role='user', content='Tư vấn chuột')
        cls.answer = Message.objects.create(conversation=cls.registered, role='assistant', content='Gợi ý chuột',
                                           products=[{'name': 'Chuột A', 'final_price': 120000}], comparison={'rows_same': []})
        cls.log = ChatTurnLog.objects.create(
            conversation=cls.registered, user_message=cls.question.content, final_answer=cls.answer.content,
            latency_ms=120, prompt_tokens=12, completion_tokens=0, loop_rounds=1,
            resolved_aliases={'_ml_purchase_intent': {'available': True, 'purchase_probability_pct': 70}},
            tool_calls=[{'name': 'search_products', 'fast_path': True}],
        )
        cls.guest = Conversation.objects.create(session_id='guest-session-xyz', title='Bàn phím')
        Message.objects.create(conversation=cls.guest, role='user', content='Xin chào')
        for _ in range(2):
            ChatTurnLog.objects.create(conversation=cls.guest, status='blocked', latency_ms=30)
        cls.empty = Conversation.objects.create(session_id='empty')
        ChatTurnLog.objects.create(conversation=cls.empty, latency_ms=9999)
        ChatTurnLog.objects.create(latency_ms=9999)

    def setUp(self):
        session = self.client.session
        session[ADMIN_SESSION_KEY] = self.admin.pk
        session.save()
        self.list_url = reverse('core:admin_chatbot_list_api')
        self.detail_url = reverse('core:admin_chatbot_detail_api', args=[self.registered.pk])
        self.page_url = reverse('core:admin_chatbot_conversations')

    def test_permissions_on_all_endpoints(self):
        for actor in (None, self.user, self.admin):
            client = Client()
            if actor:
                client.force_login(actor)
            for url in (self.page_url, self.list_url, self.detail_url):
                with self.subTest(actor=actor, url=url):
                    response = client.get(url)
                    self.assertEqual(response.status_code, 302)
                    self.assertIn(reverse('core:admin_login'), response.url)
        client = Client()
        session = client.session
        session[ADMIN_SESSION_KEY] = self.user.pk
        session.save()
        self.assertEqual(client.get(self.list_url).status_code, 302)

    def test_get_only_and_private_cache(self):
        for url in (self.page_url, self.list_url, self.detail_url):
            with self.subTest(url=url):
                self.assertEqual(self.client.post(url).status_code, 405)
        self.assertIn('no-store', self.client.get(self.list_url)['Cache-Control'])

    def test_search_fields_and_id(self):
        for q in ('Nguyễn', 'LAN@EXAMPLE.COM', 'Chuột gaming', str(self.registered.pk), f'#{self.registered.pk}'):
            with self.subTest(q=q):
                items = self.client.get(self.list_url, {'q': q}).json()['items']
                self.assertIn(self.registered.pk, [item['id'] for item in items])
        data = self.client.get(self.list_url, {'q': ' guest-session-xyz '}).json()
        self.assertEqual([i['id'] for i in data['items']], [self.guest.pk])
        self.assertEqual(self.client.get(self.list_url, {'q': 'absent'}).json()['total'], 0)

    def test_filters_no_duplicates_and_no_empty_conversations(self):
        expected = {'all': {self.registered.pk, self.guest.pk}, 'registered': {self.registered.pk},
                    'guest': {self.guest.pk}, 'blocked': {self.guest.pk}}
        for status, ids in expected.items():
            with self.subTest(status=status):
                data = self.client.get(self.list_url, {'status': status}).json()
                self.assertEqual(data['total'], len(ids))
                self.assertEqual({i['id'] for i in data['items']}, ids)

    def test_pagination_and_stable_tie_order(self):
        Conversation.objects.filter(pk__in=[self.registered.pk, self.guest.pk]).update(updated_at=timezone.now())
        first = self.client.get(self.list_url, {'limit': 1}).json()
        second = self.client.get(self.list_url, {'offset': first['next_offset'], 'limit': 1}).json()
        self.assertTrue(first['has_more'])
        self.assertFalse(second['has_more'])
        self.assertEqual(first['items'][0]['id'], self.guest.pk)
        self.assertNotEqual(first['items'][0]['id'], second['items'][0]['id'])
        self.assertEqual(second['next_offset'], 2)
        beyond = self.client.get(self.list_url, {'offset': 99}).json()
        self.assertEqual(beyond['items'], [])
        self.assertEqual(beyond['next_offset'], 99)
        self.assertFalse(beyond['has_more'])

    def test_invalid_parameters(self):
        for params in ({'offset': '-1'}, {'offset': 'abc'}, {'limit': '0'}, {'limit': '51'},
                       {'limit': 'x'}, {'status': 'bad'}, {'offset': str(10**30)}):
            with self.subTest(params=params):
                self.assertEqual(self.client.get(self.list_url, params).status_code, 400)
        self.assertEqual(self.client.get(self.list_url, {'limit': 50}).status_code, 200)
        self.assertEqual(self.client.get(self.page_url, {'conv': 'oops'}).status_code, 400)
        self.assertEqual(self.client.get(self.page_url, {'conv': '-1'}).status_code, 400)

    def test_detail_snapshot_customer_and_metrics(self):
        data = self.client.get(self.detail_url).json()
        self.assertEqual(data['owner']['customer_url'], reverse('core:admin_customer_detail', args=[101]))
        self.assertEqual([m['role'] for m in data['messages']], ['user', 'assistant'])
        answer = data['messages'][1]
        self.assertEqual(answer['products'][0]['final_price'], 120000)
        self.assertEqual(answer['comparison'], {'rows_same': []})
        self.assertEqual(answer['ai_log']['completion_tokens'], 0)
        self.assertTrue(answer['ai_log']['fast_path'])
        self.assertEqual(answer['ai_log']['_ml_purchase_intent']['purchase_probability_pct'], 70)
        self.assertEqual(data['unmatched_logs'], [])

    def test_missing_and_empty_detail(self):
        self.assertEqual(self.client.get(reverse('core:admin_chatbot_detail_api', args=[99999])).status_code, 404)
        self.assertEqual(self.client.get(self.page_url, {'conv': 99999}).status_code, 404)
        empty = self.client.get(reverse('core:admin_chatbot_detail_api', args=[self.empty.pk])).json()
        self.assertEqual(empty['messages'], [])
        self.assertEqual(empty['owner']['name'], 'Khách vãng lai')

    def test_provider_error_does_not_shift_following_log(self):
        conv = Conversation.objects.create(session_id='provider-failure')
        Message.objects.create(conversation=conv, role='user', content='Lần một')
        failed = ChatTurnLog.objects.create(conversation=conv, user_message='Lần một', final_answer='Lỗi', status='api_error')
        Message.objects.create(conversation=conv, role='user', content='Lần hai')
        answer = Message.objects.create(conversation=conv, role='assistant', content='Được')
        good = ChatTurnLog.objects.create(conversation=conv, user_message='Lần hai', final_answer='Được')
        data = _chatbot_detail_data(conv)
        self.assertEqual(data['messages'][-1]['id'], answer.pk)
        self.assertEqual(data['messages'][-1]['ai_log']['id'], good.pk)
        self.assertEqual([log['id'] for log in data['unmatched_logs']], [failed.pk])

    def test_repeated_content_matches_separate_turns(self):
        conv = Conversation.objects.create()
        ids = []
        for _ in range(2):
            Message.objects.create(conversation=conv, role='user', content='Lặp')
            Message.objects.create(conversation=conv, role='assistant', content='Trả lời')
            ids.append(ChatTurnLog.objects.create(conversation=conv, user_message='Lặp', final_answer='Trả lời').pk)
        data = _chatbot_detail_data(conv)
        self.assertEqual([m['ai_log']['id'] for m in data['messages'] if m['role'] == 'assistant'], ids)

    def test_ambiguous_logs_are_not_attached(self):
        ChatTurnLog.objects.create(conversation=self.registered, user_message=self.question.content, final_answer=self.answer.content)
        data = _chatbot_detail_data(self.registered)
        self.assertIsNone(data['messages'][1]['ai_log'])
        self.assertEqual(len(data['unmatched_logs']), 2)

    def test_old_and_malformed_json(self):
        for aliases, tools in ((None, None), ([], {}), ({'_ml_purchase_intent': 'bad'}, [None, 'bad'])):
            with self.subTest(aliases=aliases):
                ChatTurnLog.objects.filter(pk=self.log.pk).update(resolved_aliases=aliases, tool_calls=tools, prompt_tokens=None)
                log = self.client.get(self.detail_url).json()['messages'][1]['ai_log']
                self.assertEqual(log['tool_calls'], [])
                self.assertIsNone(log['_ml_purchase_intent'])
                self.assertIsNone(log['prompt_tokens'])

    def test_tool_messages_are_not_counted_or_rendered(self):
        Message.objects.create(conversation=self.registered, role='tool', content='internal')
        data = self.client.get(self.detail_url).json()
        self.assertEqual(data['message_count'], 2)
        listing = _chatbot_list_data('', 'registered', 0, 20)
        self.assertEqual(listing['items'][0]['message_count'], 2)

    def test_list_query_count_does_not_grow_with_batch(self):
        for index in range(8):
            conv = Conversation.objects.create(user=self.user, title=str(index))
            Message.objects.create(conversation=conv, role='user', content='Test')
        with CaptureQueriesContext(connection) as small:
            _chatbot_list_data('', 'all', 0, 1)
        with CaptureQueriesContext(connection) as large:
            _chatbot_list_data('', 'all', 0, 20)
        self.assertEqual(len(small), len(large))
        self.assertEqual(len(large), 2)

    def test_page_kpi_and_selected_conversation(self):
        response = self.client.get(self.page_url, {'conv': self.registered.pk, 'q': 'absent'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['active_panel'], 'chatbot')
        stats = response.context['chatbot_stats']
        self.assertEqual(stats['total_conversations'], 2)
        self.assertEqual(stats['total_turns'], 3)
        self.assertEqual(stats['blocked_turns'], 2)
        self.assertEqual(stats['avg_latency_ms'], 60)
        self.assertEqual(response.context['chatbot_initial']['detail']['id'], self.registered.pk)

    def test_page_initial_json_does_not_execute_html(self):
        payload = '</script><script>alert("history-xss")</script>'
        Message.objects.filter(pk=self.answer.pk).update(content=payload)
        response = self.client.get(self.page_url, {'conv': self.registered.pk})
        self.assertNotContains(response, payload)
        self.assertContains(response, r'\u003C/script\u003E')

    def test_page_empty_database(self):
        Conversation.objects.all().delete()
        response = self.client.get(self.page_url)
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.context['chatbot_initial']['detail'])
        self.assertIsNone(response.context['chatbot_stats']['avg_latency_ms'])

    def test_reading_does_not_mutate_chatbot_data_or_call_engine(self):
        before = list(Conversation.objects.values())
        counts = (Message.objects.count(), ChatTurnLog.objects.count())
        with patch('chatbot.engine.ChatEngine.process') as chat:
            for url in (self.page_url, self.list_url, self.detail_url):
                self.assertEqual(self.client.get(url).status_code, 200)
            chat.assert_not_called()
        self.assertEqual(before, list(Conversation.objects.values()))
        self.assertEqual(counts, (Message.objects.count(), ChatTurnLog.objects.count()))

    def test_guest_has_no_customer_link_and_missing_log(self):
        Message.objects.create(conversation=self.guest, role='assistant', content='Không có log')
        data = self.client.get(reverse('core:admin_chatbot_detail_api', args=[self.guest.pk])).json()
        self.assertIsNone(data['owner']['customer_url'])
        self.assertIsNone(data['messages'][-1]['ai_log'])
        self.assertEqual(len(data['unmatched_logs']), 2)

    def test_unavailable_intent_is_preserved(self):
        ChatTurnLog.objects.filter(pk=self.log.pk).update(resolved_aliases={
            '_ml_purchase_intent': {'available': False, 'purchase_probability_pct': 0},
        })
        data = self.client.get(self.detail_url).json()
        self.assertFalse(data['messages'][1]['ai_log']['_ml_purchase_intent']['available'])

    def test_detail_query_count_is_constant_for_long_history(self):
        conv = Conversation.objects.create(user=self.user)
        with CaptureQueriesContext(connection) as empty:
            _chatbot_detail_data(conv)
        messages = []
        for index in range(500):
            messages.extend([Message(conversation=conv, role='user', content=f'Question {index}'),
                             Message(conversation=conv, role='assistant', content='Answer ' * 50)])
        Message.objects.bulk_create(messages)
        with CaptureQueriesContext(connection) as full:
            data = _chatbot_detail_data(conv)
        self.assertEqual(len(empty), len(full))
        self.assertEqual(len(full), 3)
        self.assertEqual(len(data['messages']), 1000)

    def test_initial_selection_defaults_to_latest_conversation(self):
        response = self.client.get(self.page_url)
        self.assertEqual(response.context['chatbot_initial']['detail']['id'], self.guest.pk)
        self.assertContains(response, 'Hội thoại Chatbot')
        self.assertContains(response, 'admin-chatbot.js')
