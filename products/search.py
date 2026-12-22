import math
import re
import unicodedata

from django.db.models import Case, IntegerField, Q, Value, When

MAX_SEARCH_TERMS = 10

COMPOUND_PHRASES = (
    'không dây',
    'khong day',
    'có dây',
    'co day',
    'bàn phím',
    'ban phim',
    'tai nghe',
    'tay cầm',
    'tay cam',
)

SYNONYM_GROUPS = (
    ('không dây', 'khong day', 'wireless'),
    ('có dây', 'co day', 'wired'),
    ('chuột', 'chuot', 'mouse'),
    ('bàn phím', 'ban phim', 'keyboard'),
    ('tai nghe', 'headset', 'headphone'),
    ('tay cầm', 'tay cam', 'controller', 'gamepad'),
    ('đen', 'den', 'black'),
    ('trắng', 'trang', 'white'),
)

_SYNONYM_MAP = {}
for _group in SYNONYM_GROUPS:
    for _item in _group:
        _SYNONYM_MAP[_item] = _group

_SORTED_COMPOUNDS = sorted(COMPOUND_PHRASES, key=len, reverse=True)
_TERM_PATTERN = re.compile(
    '|'.join(rf'\b{re.escape(phrase)}\b' for phrase in _SORTED_COMPOUNDS) + r'|\S+',
    re.IGNORECASE,
)


def normalize_search_text(value):
    if not value:
        return ''
    text = str(value).replace('đ', 'd').replace('Đ', 'D')
    text = unicodedata.normalize('NFKD', text)
    text = ''.join(ch for ch in text if not unicodedata.combining(ch))
    return ' '.join(text.lower().split())


def tokenize_search_query(search_query):
    normalized_query = ' '.join((search_query or '').split())
    if not normalized_query:
        return '', []

    raw_terms = [match.group(0).lower() for match in _TERM_PATTERN.finditer(normalized_query)]
    deduped_terms = list(dict.fromkeys(raw_terms))[:MAX_SEARCH_TERMS]
    return normalized_query, deduped_terms


def get_term_variants(term):
    group = _SYNONYM_MAP.get(term)
    if not group:
        return (term,)
    return tuple(dict.fromkeys((term, *group)))


def _build_field_q(field_lookup, variants):
    q = Q()
    for variant in variants:
        q |= Q(**{field_lookup: variant})
    return q


def _build_term_q(variants, use_search_text=False):
    q = (
        _build_field_q('name__icontains', variants)
        | _build_field_q('brand__name__icontains', variants)
        | _build_field_q('category__name__icontains', variants)
        | _build_field_q('product_code__icontains', variants)
    )
    if use_search_text:
        normalized_variants = tuple(
            dict.fromkeys(
                norm for norm in (normalize_search_text(v) for v in variants) if norm
            )
        )
        if normalized_variants:
            q |= _build_field_q('search_text__icontains', normalized_variants)
    return q


def apply_product_search(queryset, search_query, use_search_text=False):
    normalized_query, terms = tokenize_search_query(search_query)
    if not normalized_query or not terms:
        return queryset.none()

    term_variants_list = [get_term_variants(term) for term in terms]

    tier1_qs = queryset
    for variants in term_variants_list:
        tier1_qs = tier1_qs.filter(_build_term_q(variants, use_search_text=use_search_text))

    if tier1_qs.exists():
        matched_qs = tier1_qs.distinct()
    elif len(term_variants_list) >= 2:
        matched_count_expr = Value(0, output_field=IntegerField())
        for variants in term_variants_list:
            matched_count_expr = matched_count_expr + Case(
                When(_build_term_q(variants, use_search_text=use_search_text), then=Value(1)),
                default=Value(0),
                output_field=IntegerField(),
            )
        min_required = math.ceil(len(term_variants_list) / 2)
        matched_qs = (
            queryset
            .annotate(matched_terms_count=matched_count_expr)
            .filter(matched_terms_count__gte=min_required)
            .distinct()
        )
    else:
        matched_qs = tier1_qs.distinct()

    relevance_expr = (
        Case(
            When(product_code__iexact=normalized_query, then=Value(120)),
            default=Value(0),
            output_field=IntegerField(),
        )
        + Case(
            When(name__icontains=normalized_query, then=Value(100)),
            default=Value(0),
            output_field=IntegerField(),
        )
        + Case(
            When(name__istartswith=normalized_query, then=Value(30)),
            default=Value(0),
            output_field=IntegerField(),
        )
    )

    for variants in term_variants_list:
        relevance_expr = (
            relevance_expr
            + Case(
                When(_build_field_q('name__icontains', variants), then=Value(10)),
                default=Value(0),
                output_field=IntegerField(),
            )
            + Case(
                When(_build_field_q('brand__name__icontains', variants), then=Value(8)),
                default=Value(0),
                output_field=IntegerField(),
            )
            + Case(
                When(_build_field_q('category__name__icontains', variants), then=Value(6)),
                default=Value(0),
                output_field=IntegerField(),
            )
        )

    return matched_qs.annotate(relevance_score=relevance_expr).distinct()
