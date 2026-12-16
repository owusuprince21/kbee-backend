from django.conf import settings


def brand(request):
    """Brand details (name, logo, contacts) for every template, e.g. admin pages."""
    return {"brand": getattr(settings, "BRAND", {})}
