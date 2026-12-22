from django import template
import re

from django.conf import settings
from django.utils.safestring import mark_safe

register = template.Library()


@register.filter
def vnd(value):
    if value in (None, ''):
        return ''
    try:
        return f"{int(value):,} đ".replace(',', '.')
    except (TypeError, ValueError):
        return ''

@register.filter
def resolve_media_urls(value):
    if not value:
        return ''

    if not getattr(settings, 'USE_R2', False):
        return value

    domain = getattr(settings, 'R2_CUSTOM_DOMAIN', '')

    if not domain:
        return value

    media_url = settings.MEDIA_URL.rstrip('/') + '/'

    pattern = r'(<img\b[^>]*?\s)src\s*=\s*(["\'])/media/'

    result = re.sub(
        pattern,
        lambda match: (
            f'{match.group(1)}src={match.group(2)}'
            f'{media_url}'
        ),
        str(value),
        flags=re.IGNORECASE,
    )

    return result