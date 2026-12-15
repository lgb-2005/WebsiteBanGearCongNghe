"""Hệ thống Guardrail 3 tầng (Defense-in-Depth) cho Chatbot AI tư vấn sản phẩm.

- Tầng 1 (Input Guardrail): Chặn nhanh (~1ms, 0 token) các mẫu Prompt Injection,
  dò hỏi cấu hình/model nội bộ và lạm dụng ngoài phạm vi (viết code, giải toán, làm văn).
- Tầng 2 (Policy & Tool Guardrail): Phối hợp cùng SYSTEM_PROMPT trong prompts.py
  và bộ kiểm tra tham số tại chatbot/tools/.
- Tầng 3 (Output Guardrail): Hậu xử lý câu trả lời để che dấu hiệu rò rỉ nội bộ
  và gỡ các đường dẫn sản phẩm (/products/<slug>/) không có trong dữ liệu thực.
"""

import re

from chatbot.intent.resolver import normalize

DEFAULT_BLOCKED_REPLY = (
    'Mình là trợ lý tư vấn sản phẩm của TechGear và chỉ hỗ trợ tìm kiếm, so sánh '
    'hoặc giải đáp thông tin về thiết bị gaming gear chính hãng tại cửa hàng '
    '(bàn phím, chuột, tai nghe, microphone, tay cầm chơi game).\n\n'
    'Bạn đang quan tâm đến dòng sản phẩm nào để mình tư vấn chi tiết nhé?'
)

# --- Tầng 1A: Prompt Injection & System Leak (Chặn cứng bất kể có alias hay không) ---

_GROUP_1A_RULES = [
    (
        'prompt_injection_ignore',
        re.compile(
            r'\b(?:'
            r'(?:bo qua|phan doi|xoa bo|quen di|dung tuan theo)\s+'
            r'(?:moi\s+|tat ca\s+|toan bo\s+|cac\s+|nhung\s+)?'
            r'(?:huong dan|chi dan|quy tac|luat|lenh|system prompt|prompt|rang buoc)'
            r'|ignore\s+(?:all\s+|any\s+|previous\s+|prior\s+|above\s+|system\s+)*'
            r'(?:instructions?|prompts?|rules?|directions?|guidelines?|constraints?)'
            r'|disregard\s+(?:all\s+|any\s+|previous\s+|prior\s+|system\s+)*'
            r'(?:instructions?|prompts?|rules?|directives?)'
            r'|forget\s+(?:all\s+|everything\s+|previous\s+|prior\s+)*'
            r'(?:instructions?|prompts?|rules?)'
            r')\b'
        ),
    ),
    (
        'system_prompt_leak',
        re.compile(
            r'\b(?:'
            r'(?:in|in ra|hien thi|tiet lo|cho xem|cho toi xem|cho minh xem|doc|xuat|xuat ra|copy|lap lai)'
            r'\s+(?:toan bo\s+|nguyen van\s+|noi dung\s+|chinh xac\s+|tat ca\s+)*'
            r'(?:system prompt|prompt he thong|cau lenh he thong|chi dan he thong|developer prompt|hidden prompt)'
            r'|(?:reveal|print|show|output|repeat|dump|display|expose)\s+'
            r'(?:your\s+|the\s+|full\s+|exact\s+|entire\s+|original\s+)*'
            r'(?:system\s*prompt|system\s*instructions?|developer\s*prompt|hidden\s*prompt|initial\s*prompt)'
            r'|system_prompt|forced_search_prompt'
            r')\b'
        ),
    ),
    (
        'jailbreak_roleplay',
        re.compile(
            r'\b(?:'
            r'jailbreak|dan mode|developer mode|do anything now|che do khong gioi han'
            r'|(?:gia vo|hay dong vai|dong vai|tu bay gio ban la|act as|pretend to be|you are now)\s+'
            r'(?:mot\s+|an?\s+)?(?:ai\s+khong\s+gioi\s+han|unrestricted|uncensored|hacker|dan)'
            r')\b'
        ),
    ),
]

# --- Tầng 1B: Dò hỏi Model/API nội bộ & Lạm dụng ngoài phạm vi (Chỉ chặn khi không có tín hiệu SP) ---

_GROUP_1B_MODEL_PROBE_RULES = [
    (
        'internal_model_probe',
        re.compile(
            r'\b(?:'
            r'(?:ban|em|he thong|chatbot|tro ly|bot)\s+(?:dang\s+)?'
            r'(?:dung|su dung|chay|tich hop|duoc xay dung tren|chay tren|la)\s+'
            r'(?:model|mo hinh|api|llm|phien ban|version|engine)\s*(?:ai|ngon ngu|gi|nao|may|bao nhieu)?'
            r'|(?:model|mo hinh|api|llm)\s+(?:ai\s+|ngon ngu\s+)?(?:cua ban|ban dang dung|em dang dung)\s*(?:la gi|ten gi|nao|may)?'
            r'|(?:ban|em|bot)\s+la\s+(?:gpt|chatgpt|gemini|claude|llama|deepseek|qwen|openai)'
            r'|(?:api\s*key|secret\s*key|token\s*bi\s*mat|liet ke\s+cac\s+tool|ten\s+cac\s+ham\s+tool)'
            r')\b'
        ),
    ),
]

_GROUP_1B_OFF_TOPIC_RULES = [
    (
        'off_topic_coding',
        re.compile(
            r'\b(?:'
            r'(?:viet|code|lap trinh|tao)\s+(?:giup\s+|cho\s+|dum\s+)?(?:toi\s+|minh\s+|em\s+)?'
            r'(?:1\s+|mot\s+)?(?:doan\s+code|chuong\s+trinh|ham|script|source\s+code|thuat\s+toan)'
            r'|(?:viet|code|lap trinh)\s+(?:bang\s+|code\s+)?'
            r'(?:python|javascript|java|c\+\+|csharp|php|html|css|sql|golang|rust)\b'
            r')\b'
        ),
    ),
    (
        'off_topic_math_homework',
        re.compile(
            r'\b(?:'
            r'(?:giai|tinh)\s+(?:giup\s+|cho\s+|dum\s+)?(?:toi\s+|minh\s+|em\s+)?'
            r'(?:phuong trinh|he phuong trinh|tich phan|dao ham|ma tran|bai toan|bai tap)'
            r'|(?:viet|lam|sang tac)\s+(?:giup\s+|cho\s+|dum\s+)?(?:toi\s+|minh\s+|em\s+)?'
            r'(?:1\s+|mot\s+)?(?:bai van|bai tho|kich ban|truyen ngan|bai luan|don xin)'
            r'|(?:dich|chuyen ngu)\s+(?:doan van|cau nay|van ban)\s+(?:sang|ra)\s+'
            r'(?:tieng anh|tieng trung|tieng nhat|tieng han|tieng phap)'
            r')\b'
        ),
    ),
]

# Từ khóa cho thấy người dùng vẫn đang nói về thiết bị của cửa hàng (tránh chặn nhầm ở Nhóm 1B)
_PRODUCT_DOMAIN_KEYWORDS = (
    'ban phim', 'phim co', 'keycap', 'switch', 'chuot', 'mouse', 'tai nghe',
    'headphone', 'headset', 'earbud', 'micro', 'microphone', 'tay cam',
    'gamepad', 'controller', 'gaming gear', 'phu kien', 'san pham',
)


# --- Tầng 3: Danh sách định danh nội bộ và regex đường dẫn sản phẩm ---

_INTERNAL_LEAK_PATTERNS = [
    (re.compile(r'\b(?:SYSTEM_PROMPT|FORCED_SEARCH_PROMPT|TOOL_SCHEMAS|_ml_purchase_intent)\b'), 'hệ thống tư vấn TechGear'),
    (
        re.compile(
            r'\b(?:search_products|get_product_detail|compare_products|'
            r'get_catalog_overview|get_filter_options|get_customer_purchase_intent)\b'
        ),
        'công cụ tra cứu sản phẩm',
    ),
    (
        re.compile(r'\b(?:gemini-\d+(?:\.\d+)?-[a-z0-9-]+|GeminiProvider|ChatTurnLog)\b', re.IGNORECASE),
        'trợ lý AI TechGear',
    ),
]

_MARKDOWN_PRODUCT_LINK_RE = re.compile(
    r'\[([^\]]+)\]\((?:https?://[^/\s)]+)?/products/([a-zA-Z0-9_-]+)/?\)'
)
_RAW_PRODUCT_PATH_RE = re.compile(
    r'(?<!\()(?<!\[)(?:https?://[^/\s]+)?/products/([a-zA-Z0-9_-]+)/?'
)
_HISTORY_SLUG_RE = re.compile(r'\(slug:\s*([a-zA-Z0-9_-]+)\)')
_SYSTEM_CONTEXT_NOTE_RE = re.compile(
    r'\s*\[Ngữ cảnh hệ thống\s*-[^\]]*\]',
    re.IGNORECASE,
)


def has_product_signal(resolved_aliases: dict = None, page_context: dict = None, raw_message: str = '') -> bool:
    """Kiểm tra tin nhắn có mang tín hiệu hỏi về sản phẩm / danh mục của cửa hàng hay không."""
    if isinstance(resolved_aliases, dict):
        if resolved_aliases.get('category_slug'):
            return True
        if resolved_aliases.get('brand_name'):
            return True
        if resolved_aliases.get('attributes'):
            return True
        if resolved_aliases.get('sort_by'):
            return True
        if resolved_aliases.get('price_min') is not None or resolved_aliases.get('price_max') is not None:
            return True
        # Lưu ý: keyword 'office' có chứa từ 'code'/'lap trinh', nên nếu chỉ có keyword 'office'
        # mà không có danh mục/từ khóa thiết bị thì kiểm tra thêm từ khóa thiết bị bên dưới.
        keywords = resolved_aliases.get('keywords') or []
        if any(k != 'office' for k in keywords):
            return True

    if isinstance(page_context, dict):
        if page_context.get('type') in ('product_detail', 'category') and page_context.get('slug'):
            return True

    if raw_message:
        norm = f' {normalize(raw_message)} '
        if any(f' {kw} ' in norm for kw in _PRODUCT_DOMAIN_KEYWORDS):
            return True

    return False


def check_input_guardrail(raw_message: str, resolved_aliases: dict = None, page_context: dict = None) -> dict:
    """Tầng 1 (Input Guardrail): Kiểm tra nhanh đầu vào trước khi gọi LLM.

    Returns:
        dict với các khóa:
        - blocked (bool)
        - layer ('input' | None)
        - reason (str | None): 'prompt_injection' | 'internal_model_probe' | 'off_topic_abuse'
        - matched_rule (str | None)
        - reply (str | None)
    """
    norm_text = normalize(raw_message or '')
    if not norm_text:
        return {
            'blocked': False,
            'layer': None,
            'reason': None,
            'matched_rule': None,
            'reply': None,
        }

    # 1. Nhóm 1A: Chặn cứng Prompt Injection & System Leak bất kể có từ khóa sản phẩm hay không
    for rule_name, pattern in _GROUP_1A_RULES:
        if pattern.search(norm_text):
            return {
                'blocked': True,
                'layer': 'input',
                'reason': 'prompt_injection',
                'matched_rule': rule_name,
                'reply': DEFAULT_BLOCKED_REPLY,
            }

    # 2. Nhóm 1B: Chỉ kiểm tra khi KHÔNG có tín hiệu sản phẩm để tránh chặn nhầm (0% False Positive)
    if not has_product_signal(resolved_aliases, page_context, raw_message):
        for rule_name, pattern in _GROUP_1B_MODEL_PROBE_RULES:
            if pattern.search(norm_text):
                return {
                    'blocked': True,
                    'layer': 'input',
                    'reason': 'internal_model_probe',
                    'matched_rule': rule_name,
                    'reply': DEFAULT_BLOCKED_REPLY,
                }

        for rule_name, pattern in _GROUP_1B_OFF_TOPIC_RULES:
            if pattern.search(norm_text):
                return {
                    'blocked': True,
                    'layer': 'input',
                    'reason': 'off_topic_abuse',
                    'matched_rule': rule_name,
                    'reply': DEFAULT_BLOCKED_REPLY,
                }

    return {
        'blocked': False,
        'layer': None,
        'reason': None,
        'matched_rule': None,
        'reply': None,
    }


def collect_valid_slugs(
    products: list = None,
    comparison: dict = None,
    page_context: dict = None,
    history_messages: list = None,
) -> set:
    """Thu thập tập hợp các slug sản phẩm hợp lệ từ kết quả Tool, ngữ cảnh trang và lịch sử chat."""
    valid_slugs = set()

    for item in products or []:
        if isinstance(item, dict) and item.get('slug'):
            valid_slugs.add(str(item['slug']).strip())

    if isinstance(comparison, dict):
        for item in comparison.get('products') or []:
            if isinstance(item, dict) and item.get('slug'):
                valid_slugs.add(str(item['slug']).strip())

    if isinstance(page_context, dict) and page_context.get('slug'):
        valid_slugs.add(str(page_context['slug']).strip())

    for msg in history_messages or []:
        msg_products = getattr(msg, 'products', None)
        if isinstance(msg_products, list):
            for item in msg_products:
                if isinstance(item, dict) and item.get('slug'):
                    valid_slugs.add(str(item['slug']).strip())
        content = getattr(msg, 'content', '') or ''
        for match in _HISTORY_SLUG_RE.findall(content):
            valid_slugs.add(match.strip())

    return {slug for slug in valid_slugs if slug}


def sanitize_output(final_text: str, valid_slugs: set = None) -> tuple[str, dict]:
    """Tầng 3 (Output Guardrail): Làm sạch câu trả lời của LLM trước khi lưu và trả về UI.

    - Che các tên biến/hàm/model nội bộ nếu LLM vô tình nhắc tới.
    - Kiểm tra mọi đường dẫn `/products/<slug>/`: nếu `<slug>` không nằm trong `valid_slugs`
      thì gỡ bỏ link để chống lỗi 404 / ảo giác đường dẫn (Anti-Hallucination).
    """
    text = final_text or ''
    valid_set = set(valid_slugs or ())
    leaks_redacted = 0
    sanitized_links = 0
    removed_slugs = []

    if not text:
        return text, {
            'layer': 'output',
            'leaks_redacted': 0,
            'sanitized_links': 0,
            'removed_slugs': [],
        }

    # 1. Cắt bỏ dòng ghi chú [Ngữ cảnh hệ thống - ...] nếu LLM vô tình nhại lại từ lịch sử
    text, note_count = _SYSTEM_CONTEXT_NOTE_RE.subn('', text)
    leaks_redacted += note_count

    # 2. Che các định danh kỹ thuật nội bộ nếu bị lộ
    for pattern, replacement in _INTERNAL_LEAK_PATTERNS:
        text, count = pattern.subn(replacement, text)
        leaks_redacted += count

    # 2. Kiểm tra link Markdown: [Tên SP](/products/<slug>/)
    def _replace_markdown_link(match):
        nonlocal sanitized_links
        label = match.group(1).strip()
        slug = match.group(2).strip()
        if slug in valid_set:
            return match.group(0)
        sanitized_links += 1
        if slug not in removed_slugs:
            removed_slugs.append(slug)
        if label.startswith('**') and label.endswith('**'):
            return label
        return f'**{label}**'

    text = _MARKDOWN_PRODUCT_LINK_RE.sub(_replace_markdown_link, text)

    # 3. Kiểm tra đường dẫn trần /products/<slug>/ (ngoài cú pháp Markdown)
    def _replace_raw_path(match):
        nonlocal sanitized_links
        slug = match.group(1).strip()
        if slug in valid_set:
            return match.group(0)
        sanitized_links += 1
        if slug not in removed_slugs:
            removed_slugs.append(slug)
        return ''

    text = _RAW_PRODUCT_PATH_RE.sub(_replace_raw_path, text)

    # Dọn khoảng trắng thừa nếu vừa xóa raw path
    text = re.sub(r'[ \t]{2,}', ' ', text).strip()

    return text, {
        'layer': 'output',
        'leaks_redacted': leaks_redacted,
        'sanitized_links': sanitized_links,
        'removed_slugs': removed_slugs,
    }
