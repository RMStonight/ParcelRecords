"""Give each release's local assets a content-based cache key."""
import hashlib
from functools import lru_cache

from django import template
from django.conf import settings
from django.templatetags.static import static

register = template.Library()


@register.simple_tag
@lru_cache(maxsize=16)
def versioned_static(path):
    # Paths come from templates. Cache per worker; updates restart the container.
    digest = hashlib.sha256((settings.BASE_DIR / 'static' / path).read_bytes()).hexdigest()[:16]
    return f'{static(path)}?v={digest}'
