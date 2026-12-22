"""Gắn mã yêu cầu (User story / NFR) vào từng test để truy vết trong junit.xml.

- Test mới: dùng ``@pytest.mark.req('US-01.AC1', ...)``.
- Test có sẵn (không muốn sửa): khai báo trong ``LEGACY_REQUIREMENTS`` (khớp theo đuôi node id).
Kết quả nằm ở thuộc tính ``requirements`` của từng ``<testcase>`` trong junit.xml;
``docs/testing/gen_traceability.py`` đọc file này để sinh ma trận truy vết.
"""

import pytest

LEGACY_REQUIREMENTS = {
    'core/tests.py::AdminChatbotHistoryTests::test_filters_no_duplicates_and_no_empty_conversations': ['US-06.AC1'],
    'core/tests.py::AdminChatbotHistoryTests::test_get_only_and_private_cache': ['US-06.AC1'],
    'core/tests.py::AdminChatbotHistoryTests::test_permissions_on_all_endpoints': ['US-06.AC1'],
    'core/tests.py::AdminChatbotHistoryTests::test_detail_snapshot_customer_and_metrics': ['US-06.AC1'],
    'core/tests.py::AdminChatbotHistoryTests::test_ambiguous_logs_are_not_attached': ['US-06.AC2'],
    'core/tests.py::AdminChatbotHistoryTests::test_repeated_content_matches_separate_turns': ['US-06.AC2'],
    'core/tests.py::AdminChatbotHistoryTests::test_provider_error_does_not_shift_following_log': ['US-06.AC2'],
    'analytics/tests.py::AdminPurchaseIntentDashboardTests::test_dashboard_kpis_filters_search_and_session_chat_link': ['US-04.AC1'],
    'analytics/tests.py::AdminPurchaseIntentDashboardTests::test_dashboard_pagination_preserves_global_kpis': ['US-04.AC2'],
    'analytics/tests.py::AdminPurchaseIntentDashboardTests::test_admin_view_context_html_and_access_control': ['US-04.AC2'],
    'chatbot/tests/test_purchase_intent.py::PurchaseIntentTests::test_admin_query_lookup_and_access_denial': ['US-05.AC1'],
    'chatbot/tests/test_purchase_intent.py::PurchaseIntentTests::test_query_validation_and_unavailable_statuses': ['US-05.AC2'],
    'chatbot/tests/test_compare.py::CompareProductsTests::test_compare_products_shape': ['US-02.AC1'],
    'chatbot/tests/test_engine.py::test_engine_includes_product_slugs_in_history_for_next_turn': ['US-02.AC1', 'US-03.AC2'],
    'chatbot/tests/test_search.py::CatalogToolTests::test_search_by_price_range_uses_effective_price': ['US-01.AC1'],
}


def pytest_configure(config):
    config.addinivalue_line('markers', 'req(*ids): mã user story / NFR mà test này kiểm chứng (truy vết)')


@pytest.fixture(autouse=True)
def _record_requirements(request):
    ids = []
    for marker in request.node.iter_markers('req'):
        ids.extend(marker.args)
    nodeid = request.node.nodeid.replace('\\', '/')
    for suffix, legacy_ids in LEGACY_REQUIREMENTS.items():
        if nodeid.endswith(suffix):
            ids.extend(legacy_ids)
    if ids:
        request.node.user_properties.append(('requirements', ','.join(sorted(set(ids)))))
