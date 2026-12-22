"""Tầng 1 của pipeline hiểu ý: rule/alias cứng, deterministic, test được.

Chạy TRƯỚC khi gọi LLM. Nếu tầng này không match rõ thì mới để LLM suy luận.
"""

import logging
import re
import unicodedata

from django.core.cache import cache

from .aliases import (
    ATTRIBUTE_ALIASES,
    BOOLEAN_LIKE_GROUPS,
    CATEGORY_ALIASES,
    KEYWORD_ALIASES,
    SORT_ALIASES,
)

logger = logging.getLogger(__name__)

VALID_PAIRS_CACHE_KEY = 'chatbot:valid_attribute_pairs:v1'
DISTINCTIVE_TOKENS_CACHE_KEY = 'chatbot:distinctive_product_tokens:v1'
BRAND_MAP_CACHE_KEY = 'chatbot:brand_map:v1'
VALID_PAIRS_CACHE_TTL = 3600

_DEFAULT_BRAND_NAMES = (
    'ACER', 'AKKO', 'Aolion', 'Asus', 'ATK', 'BigBig Won', 'DareU',
    'E-Dra', 'EasySMX', 'Elgato', 'Flydigi', 'HyperX', 'Keychron',
    'Logitech', 'MSI', 'NZXT', 'Rapoo', 'Razer', 'Sony',
)

_DEFAULT_DISTINCTIVE_TOKENS = frozenset({
    '2286', '330', '353', '5087', '9101', 'ace', 'alpine', 'astro', 'azoth',
    'barracuda', 'blackshark', 'boc', 'botany', 'camo', 'capsule', 'carbon', 'cestus',
    'cetra', 'cloud', 'core', 'counter', 'dash', 'deathadder', 'direwolf',
    'dualshock', 'extreme', 'flight', 'flipcast', 'gale', 'glacier',
    'hammerhead', 'haste', 'hatsune', 'hero', 'hyperspeed', 'keris', 'kithara',
    'kraken', 'lannesiana', 'lightspeed', 'lightsync', 'lord', 'magenta',
    'mercury', 'miku', 'mlg', 'morph', 'mysteries', 'nest', 'niko', 'nimbus',
    'origin', 'pelta', 'phantom', 'piano', 'predator', 'prunus', 'pulsefire',
    'quadcast', 'quan', 'quartz', 'reaper', 'rog', 'scope', 'seiren', 'snow',
    'solocast', 'storm', 'strike', 'strix', 'superlight', 'superstrike',
    'tour', 'tuf', 'vader', 'verge', 'versa', 'viper', 'wave', 'world', 'wukong',
})

_EXTRA_GENERIC_PRODUCT_WORDS = frozenset({
    'hall', 'effect', 'dual', 'pro', 'mini', 'max', 'ultra', 'lite', 'air', 'rgb',
    'plus', 'edition', 'gen', 'ii', 'iii', 'se', 'tmr', 'he', 'wl', 'rf', 'nearlink',
    'mode', 'tri', 'silent', 'comfort', 'signature', 'chinh', 'hang', 'bao', 'hanh',
    'thang', 'cu', 'may', 'bh', 'cho', 'va', 'co', 'khong', 'day', 'mau',
    'pc', 'laptop', 'steam', 'android', 'ios', 'windows', 'macos', 'switch', 'ps4', 'ps5',
    'fo4', 'fc', 'online', 'ho', 'tro', 'da', 'nen', 'tang', 'choi', 'game', 'gaming',
    'controller', 'headset', 'headphone', 'earphone', 'earbuds', 'mouse', 'keyboard', 'keycap',
    'ban', 'phim', 'chuot', 'tai', 'nghe', 'micro', 'microphone', 'mic', 'tay', 'cam',
    'den', 'trang', 'hong', 'do', 'xam', 'xanh', 'duong', 'la', 'tim', 'vang', 'bac', 'be', 'dam', 'ngoc',
    'black', 'white', 'pink', 'red', 'gray', 'grey', 'blue', 'green', 'yellow', 'purple',
    'orange', 'silver', 'gold', 'dark', 'pattern', 'gradient', 'for', 'nam', 'viet', 'open',
    '100', '104', '108', '150', '200', '300', '400', '500', '600', '800',
    '1000', '2000', '4000', '8000', '2024', '2025', '2026',
})

_LEADING_QUESTION_PREFIX_RE = re.compile(
    r'^(?:(?:chao\s+shop|shop\s+oi|ad\s+oi|cho\s+(?:minh|toi|em)\s+hoi)\s*,?\s*)?'
    r'(?:(?:ben\s+(?:ban|minh|shop)|shop\s+(?:minh|ban)?|cua\s+hang\s+(?:minh|ban)?|o\s+day)\s+)?'
    r'(?:hien\s+|dang\s+)?(?:co\s+ban|co\s+san|co(?!\s+(?:day|rung|chan\s+de|mic\s+dam\s+thoai)\b))\s+'
)

_SPEC_UNIT_RE = re.compile(
    r'^(?:\d+(?:k|tr|trieu|cu|m|mah|dpi|hz|khz|ghz|mode|lit|nghin|ngan|d|dong|vnd)'
    r'|\d{1,3}(?:g|gr|h|gio|mm|cm|w|pin|nut|phim|sao|thang|nam)'
    r'|\d+tr\d+|ps[45]|bt\d+|24ghz|35mm|type-c|usb\d*|fo4|fc\d*)$'
)
_DOTTED_SPEC_RE = re.compile(
    r'(?<![0-9a-z])(?:2\.4\s*(?:ghz|g)|3\.5\s*mm|bt\s*\d+(?:\.\d+)?|usb\s*\d+(?:\.\d+)?|1:1)(?![0-9a-z])'
)
_ALPHANUM_MODEL_TOKEN_RE = re.compile(
    r'(?<![0-9a-z])(?:[a-z]+\d+[a-z0-9-]*|\d+[a-z]+[a-z0-9-]*)(?![0-9a-z])'
)

# Khi cả hai alias trong cặp cùng match, chỉ giữ một (xem _resolve_conflicts).
ALIAS_CONFLICTS = [
    ('wireless', 'wired'),
    ('compact', 'fullsize'),
    ('in_ear', 'over_ear'),
    ('ergonomic', 'symmetric'),
    ('cardioid', 'omnidirectional'),
]

SORT_CHOICES = ('relevance', 'price_asc', 'price_desc', 'rating', 'popular')


# --- Chuẩn hoá văn bản --------------------------------------------------------

def normalize(text):
    """Lowercase + bỏ dấu tiếng Việt. ``đ``/``Đ`` phải xử lý tay vì NFD không tách."""
    if not text:
        return ''

    text = text.lower().replace('đ', 'd')
    text = unicodedata.normalize('NFD', text)
    text = ''.join(char for char in text if unicodedata.category(char) != 'Mn')
    text = unicodedata.normalize('NFC', text)
    return re.sub(r'\s+', ' ', text).strip()


def _strip_leading_question_prefix(normalized_text):
    """Cắt cụm hỏi dẫn nhập ở đầu câu ('bên bạn có...', 'shop có...', 'có bán...')
    nhưng bảo toàn 'có dây', 'có rung', 'có chân đế' nếu đứng đầu câu."""
    if not normalized_text:
        return ''
    return _LEADING_QUESTION_PREFIX_RE.sub('', normalized_text, count=1).strip()


def _keyword_pattern(keyword):
    return re.compile(
        r'(?<![0-9a-z])' + re.escape(keyword) + r'(?![0-9a-z])'
    )


_NEGATION_PREFIX_RE = re.compile(
    r'(?:^|\s)(?:khong|ko|chua|chang|chan|ghet|tranh|tru|bo|dung)\s+'
    r'(?:(?:can|thich|muon|co|dung|lay|chon|ua|xai)\s+)?$'
)


def _is_negated(normalized_text, match_start, normalized_keyword):
    if normalized_keyword.startswith(('khong ', 'chong ')):
        return False
    prefix = normalized_text[max(0, match_start - 30):match_start]
    return bool(_NEGATION_PREFIX_RE.search(prefix))


def _find(normalized_text, keyword, ignore_negated=False):
    """Trả vị trí match đầu tiên theo ranh giới từ, hoặc None."""
    normalized_kw = normalize(keyword)
    for match in _keyword_pattern(normalized_kw).finditer(normalized_text):
        pos = match.start()
        if ignore_negated and _is_negated(normalized_text, pos, normalized_kw):
            continue
        return pos
    return None


# --- Parser giá tiếng Việt ----------------------------------------------------

_UNIT_MULTIPLIERS = (
    ('trieu', 1_000_000),
    ('tr', 1_000_000),
    ('cu', 1_000_000),
    ('m', 1_000_000),
    ('lit', 100_000),
    ('nghin', 1_000),
    ('ngan', 1_000),
    ('k', 1_000),
)

_AMOUNT = r'(\d+(?:[.,]\d+)*)\s*(?:(trieu|tr|cu|m|lit|nghin|ngan|k)(?![0-9a-z]))?'

_SHORTHAND_HALF_RE = re.compile(
    r'(?<![0-9a-z])(\d+)\s*(?:trieu|tr|cu|m)\s*ruoi(?![0-9a-z])'
)
_SHORTHAND_DECIMAL_RE = re.compile(
    r'(?<![0-9a-z])(\d+)\s*(?:trieu|tr|cu|m)\s*(\d{1,2})(?![0-9a-z])'
)


def _normalize_shorthand_prices(normalized_text):
    text = _SHORTHAND_HALF_RE.sub(r'\1.5 trieu', normalized_text)
    text = _SHORTHAND_DECIMAL_RE.sub(r'\1.\2 trieu', text)
    return text

# Không ai đặt ngân sách dưới mốc này; số nhỏ hơn mà không kèm đơn vị thì
# gần như chắc chắn là DPI / số nút / số phím / mã model, không phải giá.
_MIN_PLAUSIBLE_PRICE = 50_000

_RANGE_RE = re.compile(
    r'(?:tu|khoang|trong khoang|gia)?\s*' + _AMOUNT +
    r'\s*(?:den|-|–|toi|~)\s*' + _AMOUNT
)
_MAX_RE = re.compile(
    r'(?:duoi|khong qua|toi da|it hon|re hon|<=?|nho hon)\s*' + _AMOUNT
)
_MIN_RE = re.compile(
    r'(?:tren|hon|cao hon|lon hon|>=?|tu)\s*' + _AMOUNT + r'(?:\s*tro len)?'
)
_AROUND_RE = re.compile(
    r'(?:khoang|tam|tam co|gia co|chung|xap xi)\s*' + _AMOUNT
)


def _parse_amount(raw_number, unit):
    if not raw_number:
        return None

    cleaned = raw_number
    if re.fullmatch(r'\d{1,3}(?:[.,]\d{3})+', cleaned):
        cleaned = re.sub(r'[.,]', '', cleaned)
    else:
        cleaned = cleaned.replace(',', '.')

    try:
        amount = float(cleaned)
    except ValueError:
        return None

    if unit:
        for prefix, multiplier in _UNIT_MULTIPLIERS:
            if unit == prefix:
                amount *= multiplier
                break

    if amount <= 0:
        return None

    if not unit and amount < _MIN_PLAUSIBLE_PRICE:
        return None

    return int(round(amount))


def parse_price(text):
    """Trích (price_min, price_max) từ câu tiếng Việt. Trả (None, None) nếu không rõ."""
    normalized_text = _strip_leading_question_prefix(normalize(text))
    if not normalized_text:
        return None, None
    normalized_text = _normalize_shorthand_prices(normalized_text)

    range_match = _RANGE_RE.search(normalized_text)
    if range_match:
        low_number, low_unit, high_number, high_unit = range_match.groups()
        # "tu 1 den 2 trieu" -> đơn vị của cận dưới mượn từ cận trên
        low = _parse_amount(low_number, low_unit or high_unit)
        high = _parse_amount(high_number, high_unit)
        if low and high and low > high:
            low, high = high, low
        if low or high:
            return low, high

    max_match = _MAX_RE.search(normalized_text)
    if max_match:
        high = _parse_amount(*max_match.groups())
        if high:
            return None, high

    min_match = _MIN_RE.search(normalized_text)
    if min_match:
        low = _parse_amount(*min_match.groups())
        if low:
            return low, None

    around_match = _AROUND_RE.search(normalized_text)
    if around_match:
        center = _parse_amount(*around_match.groups())
        if center:
            return int(center * 0.8), int(center * 1.2)

    return None, None


_EXCLUSIVE_MAX_PREFIXES = ('duoi', 'it hon', 're hon', 'nho hon')


def is_price_max_exclusive(text):
    """True khi cận trên là "dưới X" (không gồm X); "tối đa/không quá X" thì gồm X."""
    normalized_text = _strip_leading_question_prefix(normalize(text))
    if not normalized_text:
        return False
    normalized_text = _normalize_shorthand_prices(normalized_text)
    if _RANGE_RE.search(normalized_text):
        return False
    max_match = _MAX_RE.search(normalized_text)
    if not max_match:
        return False
    matched = max_match.group(0)
    return matched.startswith(_EXCLUSIVE_MAX_PREFIXES) or (
        matched.startswith('<') and not matched.startswith('<=')
    )


# --- Resolve alias ------------------------------------------------------------

def _match_category(normalized_text):
    best = None
    for category_slug, keywords in CATEGORY_ALIASES.items():
        for keyword in keywords:
            position = _find(normalized_text, keyword)
            if position is None:
                continue
            candidate = (len(keyword), -position, category_slug)
            if best is None or candidate > best:
                best = candidate
    return best[2] if best else None


def _match_attribute_aliases(normalized_text):
    """Trả {alias_key: (position, keyword_length)} của lần match SỚM NHẤT."""
    matches = {}
    for alias_key, spec in ATTRIBUTE_ALIASES.items():
        best = None
        for keyword in spec['keywords']:
            position = _find(normalized_text, keyword, ignore_negated=True)
            if position is None:
                continue
            candidate = (position, -len(keyword))
            if best is None or candidate < best:
                best = candidate
        if best:
            matches[alias_key] = (best[0], -best[1])
    return matches


def _resolve_conflicts(matches):
    """Khi cả hai alias đối lập cùng match: giữ alias xuất hiện SỚM HƠN trong câu,
    vì người dùng thường nói ý chính trước ("bàn phím nhỏ gọn, không cần fullsize").
    Nếu cùng vị trí thì giữ alias có keyword dài hơn.

    Hạn chế đã biết: tầng rule không hiểu phủ định ("không cần..."). Heuristic
    vị trí xử lý được phần lớn trường hợp; phần còn lại để LLM ở tầng 2 sửa.
    """
    for left, right in ALIAS_CONFLICTS:
        if left not in matches or right not in matches:
            continue

        left_position, left_length = matches[left]
        right_position, right_length = matches[right]

        if left_position < right_position:
            loser = right
        elif right_position < left_position:
            loser = left
        else:
            loser = right if left_length >= right_length else left

        matches.pop(loser, None)

    return matches


def _match_keywords(normalized_text):
    found = []
    for alias_key, keywords in KEYWORD_ALIASES.items():
        if any(_find(normalized_text, keyword, ignore_negated=True) is not None for keyword in keywords):
            found.append(alias_key)
    return found


def _match_sort(normalized_text):
    best = None
    for sort_key, keywords in SORT_ALIASES.items():
        for keyword in keywords:
            position = _find(normalized_text, keyword)
            if position is None:
                continue
            candidate = (len(keyword), -position, sort_key)
            if best is None or candidate > best:
                best = candidate
    return best[2] if best else None


def _load_brand_map():
    """Trả list [(normalized_brand, canonical_brand_name), ...] sắp xếp dài -> ngắn."""
    cached = cache.get(BRAND_MAP_CACHE_KEY)
    if cached is not None:
        return cached

    brand_names = list(_DEFAULT_BRAND_NAMES)
    try:
        from products.models import Brand
        db_names = list(Brand.objects.values_list('name', flat=True))
        if db_names:
            seen_lower = {b.lower() for b in brand_names}
            for name in db_names:
                if name and name.lower() not in seen_lower:
                    brand_names.append(name)
                    seen_lower.add(name.lower())
    except Exception:
        pass

    pairs = []
    for name in brand_names:
        norm_b = normalize(name)
        if norm_b:
            pairs.append((norm_b, name))
    pairs.sort(key=lambda item: (-len(item[0]), item[0]))
    cache.set(BRAND_MAP_CACHE_KEY, pairs, VALID_PAIRS_CACHE_TTL)
    return pairs


def _match_brands(normalized_text):
    """Khớp tên thương hiệu theo biên từ (\b), ưu tiên tên dài trước."""
    if not normalized_text:
        return []
    matched = []
    seen_lower = set()
    for norm_brand, canonical_name in _load_brand_map():
        if _find(normalized_text, norm_brand, ignore_negated=True) is not None:
            if canonical_name.lower() not in seen_lower:
                matched.append(canonical_name)
                seen_lower.add(canonical_name.lower())
    return matched


def _build_generic_product_words(brand_names=None):
    """Tự động hợp nhất từ đơn từ toàn bộ alias dictionaries + Brand + từ tính năng chung."""
    words = set(_EXTRA_GENERIC_PRODUCT_WORDS)
    for kws in CATEGORY_ALIASES.values():
        for kw in kws:
            words.update(re.findall(r'[a-z0-9]+', normalize(kw)))
    for spec in ATTRIBUTE_ALIASES.values():
        for kw in spec['keywords']:
            words.update(re.findall(r'[a-z0-9]+', normalize(kw)))
    for kws in KEYWORD_ALIASES.values():
        for kw in kws:
            words.update(re.findall(r'[a-z0-9]+', normalize(kw)))
    for kws in SORT_ALIASES.values():
        for kw in kws:
            words.update(re.findall(r'[a-z0-9]+', normalize(kw)))
    for _norm_b, canonical_name in (brand_names or _load_brand_map()):
        words.update(re.findall(r'[a-z0-9]+', normalize(canonical_name)))
    return words


def _load_distinctive_product_tokens():
    """Trả set các token đặc trưng (tên dòng/mã model) của 134 sản phẩm trong RAM."""
    cached = cache.get(DISTINCTIVE_TOKENS_CACHE_KEY)
    if cached is not None:
        return cached

    tokens = set(_DEFAULT_DISTINCTIVE_TOKENS)
    try:
        from products.models import Product
        db_names = list(
            Product.objects.filter(is_active=True, deleted_at__isnull=True)
            .values_list('name', flat=True)
        )
        if db_names:
            generic_words = _build_generic_product_words()
            db_tokens = set()
            for name in db_names:
                norm = normalize(name)
                for tok in re.findall(r'[a-z0-9]+', norm):
                    if tok in generic_words:
                        continue
                    if tok.isdigit():
                        if 3 <= len(tok) <= 4:
                            db_tokens.add(tok)
                    elif not any(c.isdigit() for c in tok) and len(tok) >= 3:
                        db_tokens.add(tok)
            tokens |= db_tokens
    except Exception:
        pass

    cache.set(DISTINCTIVE_TOKENS_CACHE_KEY, tokens, VALID_PAIRS_CACHE_TTL)
    return tokens


def has_specific_product_signal(raw_message: str, resolved_aliases: dict = None) -> bool:
    """Phát hiện câu hỏi đang nhắm tới một tên/mã sản phẩm cụ thể (< 0.5ms)."""
    norm_text = _strip_leading_question_prefix(normalize(raw_message))
    if not norm_text:
        return False

    # 1. Chỉ xóa các span giá tiền khi câu thực sự có đề cập mức giá hợp lệ
    cleaned = _normalize_shorthand_prices(norm_text)
    price_min, price_max = parse_price(raw_message)
    if price_min is not None or price_max is not None:
        for price_re in (_RANGE_RE, _MAX_RE, _MIN_RE, _AROUND_RE):
            cleaned = price_re.sub(' ', cleaned)

    # 2. Xóa các cụm thông số kỹ thuật có dấu chấm ('2.4ghz', '3.5mm', 'bt5.3', '1:1')
    cleaned = _DOTTED_SPEC_RE.sub(' ', cleaned)

    # 3. Tín hiệu 1: Regex mã model chữ+số (loại trừ đuôi đơn vị thông số qua _SPEC_UNIT_RE)
    for match in _ALPHANUM_MODEL_TOKEN_RE.finditer(cleaned):
        token = match.group(0).strip('-')
        if not token or _SPEC_UNIT_RE.match(token):
            continue
        return True

    # 4. Tín hiệu 2: Đối chiếu tập distinctive_model_tokens của 134 sản phẩm trong RAM
    distinctive_tokens = _load_distinctive_product_tokens()
    for word in re.findall(r'[a-z0-9]+', cleaned):
        if word in distinctive_tokens:
            return True

    return False


def resolve_aliases(text):
    """Tầng 1: suy ra filter từ luật cứng. Không gọi LLM."""
    raw_normalized = normalize(text)
    cleaned_normalized = _strip_leading_question_prefix(raw_normalized)

    category_slug = _match_category(cleaned_normalized) or _match_category(raw_normalized)
    attribute_matches = _resolve_conflicts(_match_attribute_aliases(cleaned_normalized))

    # Không bao giờ gắn has_mic ('microphone': ['co']) khi danh mục chính là 'microphone'
    if category_slug == 'microphone':
        attribute_matches.pop('has_mic', None)

    attributes = {}
    for alias_key in attribute_matches:
        for group_slug, value_slugs in ATTRIBUTE_ALIASES[alias_key]['attributes'].items():
            bucket = attributes.setdefault(group_slug, [])
            for value_slug in value_slugs:
                if value_slug not in bucket:
                    bucket.append(value_slug)

    price_min, price_max = parse_price(text)
    brand_names = _match_brands(cleaned_normalized)

    result = {
        'category_slug': category_slug,
        'brand_name': brand_names,
        'attributes': attributes,
        'keywords': _match_keywords(cleaned_normalized),
        'sort_by': _match_sort(cleaned_normalized),
        'price_min': price_min,
        'price_max': price_max,
        'matched': sorted(attribute_matches.keys()),
    }
    if price_min is None and price_max is not None and is_price_max_exclusive(text):
        result['price_max_exclusive'] = True
    return result


# --- Validate ngược với DB ----------------------------------------------------

def _load_valid_pairs():
    """Trả {(group_slug, value_slug), ...} của mọi AttributeValue đang active."""
    cached = cache.get(VALID_PAIRS_CACHE_KEY)
    if cached is not None:
        return cached

    from products.models import AttributeValue

    pairs = set(
        AttributeValue.objects.filter(
            is_active=True,
            group__is_active=True,
        ).values_list('group__slug', 'slug')
    )

    cache.set(VALID_PAIRS_CACHE_KEY, pairs, VALID_PAIRS_CACHE_TTL)
    return pairs


def _load_groups_for_category(category_slug):
    """Trả set group_slug áp dụng cho category (group không gắn category nào = áp dụng tất cả)."""
    from django.db.models import Q

    from products.models import AttributeGroup

    cache_key = f'chatbot:groups_for_category:v1:{category_slug}'
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    groups = set(
        AttributeGroup.objects.filter(is_active=True).filter(
            Q(categories__isnull=True) | Q(categories__slug=category_slug)
        ).values_list('slug', flat=True)
    )

    cache.set(cache_key, groups, VALID_PAIRS_CACHE_TTL)
    return groups


def validate_filters_against_db(attributes, category_slug=None):
    """Chỉ giữ cặp (group_slug, value_slug) tồn tại thật và hợp lệ với category.

    Cặp không hợp lệ bị loại bỏ kèm warning, KHÔNG raise (cạm bẫy: LLM/alias
    có thể bịa slug, không được để vỡ request).
    """
    if not attributes:
        return {}

    valid_pairs = _load_valid_pairs()
    allowed_groups = _load_groups_for_category(category_slug) if category_slug else None

    cleaned = {}
    dropped = []

    for group_slug, raw_values in attributes.items():
        if allowed_groups is not None and group_slug not in allowed_groups:
            dropped.append(f'{group_slug}:* (group không áp dụng cho {category_slug})')
            continue

        if isinstance(raw_values, str):
            raw_values = [raw_values]

        boolean_whitelist = BOOLEAN_LIKE_GROUPS.get(group_slug)

        kept = []
        for value_slug in raw_values or []:
            value_slug = str(value_slug).strip()
            if not value_slug:
                continue
            if boolean_whitelist and value_slug not in boolean_whitelist:
                dropped.append(f'{group_slug}:{value_slug} (group boolean, chỉ nhận co/khong)')
                continue
            if (group_slug, value_slug) not in valid_pairs:
                dropped.append(f'{group_slug}:{value_slug} (không tồn tại trong DB)')
                continue
            if value_slug not in kept:
                kept.append(value_slug)

        if kept:
            cleaned[group_slug] = kept

    if dropped:
        logger.warning('chatbot: bỏ %d filter không hợp lệ: %s', len(dropped), '; '.join(dropped))

    return cleaned


def normalize_sort_by(sort_by):
    if sort_by in SORT_CHOICES:
        return sort_by
    return 'relevance'


def invalidate_filter_caches(*args, **kwargs):
    """Gọi khi dữ liệu thuộc tính / sản phẩm / thương hiệu thay đổi (dùng trong test hoặc signal)."""
    cache.delete_many([
        VALID_PAIRS_CACHE_KEY,
        DISTINCTIVE_TOKENS_CACHE_KEY,
        BRAND_MAP_CACHE_KEY,
    ])
