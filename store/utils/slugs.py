from __future__ import annotations

from django.utils.text import slugify


def unique_slug(instance, source: str, *, field: str = "slug", scope: dict | None = None) -> str:
    """
    A slug for `source` that no other row uses (within `scope`, e.g. {"region": 3}).

    "Dell XPS 15" -> "dell-xps-15", then "dell-xps-15-2", "dell-xps-15-3", ...
    Respects the field's max_length. Falls back to the model name when the
    source has no sluggable characters.
    """
    model = instance.__class__
    max_length = model._meta.get_field(field).max_length or 50
    base = slugify(source or "")[:max_length].strip("-") or model._meta.model_name

    others = model._default_manager.filter(**(scope or {}))
    if instance.pk:
        others = others.exclude(pk=instance.pk)

    candidate, n = base, 2
    while others.filter(**{field: candidate}).exists():
        suffix = f"-{n}"
        candidate = f"{base[: max_length - len(suffix)].rstrip('-')}{suffix}"
        n += 1
    return candidate
