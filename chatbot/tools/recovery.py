from decimal import Decimal

from django.db.models import Count, DecimalField, Q
from django.db.models.functions import Coalesce

from chatbot.serializers import serialize_pair
from products.models import Category, Product, ProductAttribute


def _base_queryset():
    return Product.objects.filter(
        is_active=True,
        deleted_at__isnull=True,
    ).annotate(
        effective_price=Coalesce(
            'discount_price',
            'price',
            output_field=DecimalField(max_digits=10, decimal_places=2),
        )
    )


def _apply_common_filters(queryset, category=None, brand_names=None, price_min=None, price_max=None,
                          attributes=None, in_stock=False):
    if category is not None:
        queryset = queryset.filter(category=category)

    if brand_names:
        brand_query = Q()
        for name in brand_names:
            brand_query |= Q(brand__name__iexact=name)
        queryset = queryset.filter(brand_query)

    if price_min is not None:
        queryset = queryset.filter(effective_price__gte=price_min)
    if price_max is not None:
        queryset = queryset.filter(effective_price__lte=price_max)

    if in_stock:
        queryset = queryset.filter(stock__gt=0)

    if attributes:
        queryset = queryset.filter_by_attributes(**attributes)

    return queryset


def _serialize_suggestions(products):
    llm_results, ui_results = serialize_pair(products)
    return {
        'results': llm_results,
        'ui_results': ui_results,
    }


def _apply_keyword_filter(queryset, keyword):
    if not keyword:
        return queryset
    from .catalog import _apply_keyword_search
    return _apply_keyword_search(queryset, keyword)


def _try_price_relaxation(keyword, category, brand_names, price_min, price_max, attributes, in_stock, sort_by, limit):
    if price_min is None and price_max is None:
        return None

    new_min = price_min
    new_max = price_max
    applied = []

    if price_min is not None:
        new_min = max(Decimal('0'), price_min * Decimal('0.8'))
        applied.append(f'price_min:{int(price_min)}->{int(new_min)}')
    if price_max is not None:
        new_max = price_max * Decimal('1.2')
        applied.append(f'price_max:{int(price_max)}->{int(new_max)}')

    queryset = _apply_common_filters(
        _base_queryset(),
        category=category,
        brand_names=brand_names,
        price_min=new_min,
        price_max=new_max,
        attributes=attributes,
        in_stock=in_stock,
    )
    queryset = _apply_keyword_filter(queryset, keyword)

    products = list(queryset.order_by('-rating', 'effective_price', 'name').with_related_data()[:limit])
    if not products:
        return None

    payload = _serialize_suggestions(products)
    payload.update({
        'exact_match': False,
        'applied': applied,
        'dropped_filters': [],
        'dropped_groups': [],
        'strategy': 'price_relaxation',
    })
    return payload


def _group_usage_counts(attributes):
    """Tính độ phổ biến theo từng group_slug (số sản phẩm có gắn group đó)."""
    groups = []
    for group_slug, values in (attributes or {}).items():
        val_list = [str(v).strip() for v in (values or []) if str(v).strip()]
        if not val_list:
            continue
        count = ProductAttribute.objects.filter(
            attribute_value__group__slug=group_slug,
            attribute_value__slug__in=val_list,
        ).values('product_id').distinct().count()
        groups.append((count, group_slug, val_list))
    return sorted(groups, key=lambda item: (item[0], item[1]))


def _try_attribute_relaxation(keyword, category, brand_names, price_min, price_max, attributes, in_stock, limit):
    if not attributes:
        return None

    dropped_filters = []
    dropped_groups = []
    current_attributes = {group: list(values) for group, values in (attributes or {}).items()}

    for _count, group_slug, val_list in _group_usage_counts(current_attributes):
        current_attributes.pop(group_slug, None)
        dropped_groups.append(group_slug)
        dropped_filters.extend(f'{group_slug}:{val}' for val in val_list)

        queryset = _apply_common_filters(
            _base_queryset(),
            category=category,
            brand_names=brand_names,
            price_min=price_min,
            price_max=price_max,
            attributes=current_attributes,
            in_stock=in_stock,
        )
        queryset = _apply_keyword_filter(queryset, keyword)

        products = list(queryset.order_by('-rating', 'effective_price', 'name').with_related_data()[:limit])
        if products:
            payload = _serialize_suggestions(products)
            payload.update({
                'exact_match': False,
                'applied': [],
                'dropped_filters': dropped_filters,
                'dropped_groups': dropped_groups,
                'strategy': 'attribute_relaxation',
            })
            return payload

    return None


def _try_keyword_without_category(keyword, category, brand_names, price_min, price_max, attributes, in_stock, limit):
    if not keyword or category is None:
        return None

    queryset = _apply_common_filters(
        _base_queryset(),
        category=None,
        brand_names=brand_names,
        price_min=price_min,
        price_max=price_max,
        attributes={},
        in_stock=in_stock,
    )
    queryset = _apply_keyword_filter(queryset, keyword)
    products = list(queryset.order_by('-rating', 'effective_price', 'name').with_related_data()[:limit])
    if not products:
        return None

    dropped_filters = [f'category:{category.slug}']
    for group_slug, values in (attributes or {}).items():
        for val in values or []:
            dropped_filters.append(f'{group_slug}:{val}')

    payload = _serialize_suggestions(products)
    payload.update({
        'exact_match': False,
        'applied': [f'drop_category:{category.slug}'],
        'dropped_filters': dropped_filters,
        'dropped_groups': list((attributes or {}).keys()),
        'strategy': 'keyword_only_relaxation',
    })
    return payload


def _try_parent_category(keyword, category, brand_names, price_min, price_max, attributes, in_stock, limit):
    if category is None or category.parent_id is None:
        return None

    parent = Category.objects.filter(pk=category.parent_id).first()
    if parent is None:
        return None

    queryset = _apply_common_filters(
        _base_queryset(),
        category=parent,
        brand_names=brand_names,
        price_min=price_min,
        price_max=price_max,
        attributes={},
        in_stock=in_stock,
    )
    queryset = _apply_keyword_filter(queryset, keyword)

    products = list(queryset.order_by('-rating', 'effective_price', 'name').with_related_data()[:limit])
    if not products:
        return None

    payload = _serialize_suggestions(products)
    payload.update({
        'exact_match': False,
        'applied': [f'category:{category.slug}->{parent.slug}'],
        'dropped_filters': list(attributes.keys()),
        'dropped_groups': list(attributes.keys()),
        'strategy': 'parent_category',
    })
    return payload


def _fallback_products(category, brand_names, in_stock, limit, keyword='', attributes=None):
    queryset = _base_queryset()
    if category is not None:
        queryset = queryset.filter(category=category)
    if brand_names:
        brand_query = Q()
        for name in brand_names:
            brand_query |= Q(brand__name__iexact=name)
        queryset = queryset.filter(brand_query)
    if in_stock:
        queryset = queryset.filter(stock__gt=0)

    products = []
    if keyword:
        from .catalog import _build_token_query, _tokenize_search_keyword
        tokens = _tokenize_search_keyword(keyword)
        for token in tokens:
            if token.startswith('__'):
                continue
            candidate_qs = queryset.filter(_build_token_query(token))
            products = list(
                candidate_qs.order_by('-rating', '-view_count', 'effective_price', 'name')
                .with_related_data()[:limit]
            )
            if products:
                break

    if not products:
        products = list(queryset.order_by('-rating', '-view_count', 'effective_price', 'name').with_related_data()[:limit])
    if not products and category is not None:
        products = list(
            _base_queryset().filter(category=category).order_by('-rating', '-view_count', 'effective_price', 'name').with_related_data()[:limit]
        )

    dropped_filters = []
    for group_slug, values in (attributes or {}).items():
        for val in values or []:
            dropped_filters.append(f'{group_slug}:{val}')

    payload = _serialize_suggestions(products)
    payload.update({
        'exact_match': False,
        'applied': [],
        'dropped_filters': dropped_filters,
        'dropped_groups': list((attributes or {}).keys()),
        'strategy': 'fallback_top_rated',
    })
    return payload


def recover_no_results(keyword='', category=None, brand_names=None, price_min=None, price_max=None,
                       attributes=None, in_stock=False, sort_by='relevance', limit=5):
    keyword = ' '.join((keyword or '').split())
    attributes = attributes or {}
    brand_names = brand_names or []

    if keyword:
        strategies = (
            lambda: _try_attribute_relaxation(keyword, category, brand_names, price_min, price_max, attributes, in_stock, limit),
            lambda: _try_price_relaxation(keyword, category, brand_names, price_min, price_max, attributes, in_stock, sort_by, limit),
            lambda: _try_keyword_without_category(keyword, category, brand_names, price_min, price_max, attributes, in_stock, limit),
            lambda: _try_parent_category(keyword, category, brand_names, price_min, price_max, attributes, in_stock, limit),
        )
    else:
        strategies = (
            lambda: _try_price_relaxation(keyword, category, brand_names, price_min, price_max, attributes, in_stock, sort_by, limit),
            lambda: _try_attribute_relaxation(keyword, category, brand_names, price_min, price_max, attributes, in_stock, limit),
            lambda: _try_parent_category(keyword, category, brand_names, price_min, price_max, attributes, in_stock, limit),
        )

    for strategy in strategies:
        result = strategy()
        if result is not None:
            return result

    return _fallback_products(category, brand_names, in_stock, limit, keyword=keyword, attributes=attributes)
