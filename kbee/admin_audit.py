"""Record admin sign-in steps in store.AdminSignInEvent (never breaks a sign-in)."""
import ipaddress
import logging

log = logging.getLogger(__name__)


def client_ip(request) -> str | None:
    # Dokploy's proxy (Traefik) puts the visitor first in X-Forwarded-For
    for raw in (request.META.get("HTTP_CF_CONNECTING_IP", ""), request.META.get("HTTP_X_FORWARDED_FOR", ""), request.META.get("REMOTE_ADDR", "")):
        raw = (raw or "").split(",")[0].strip()
        try:
            return str(ipaddress.ip_address(raw))
        except ValueError:
            continue
    return None


def record(request, kind: str, user=None, username: str = "") -> None:
    try:
        from store.models import AdminSignInEvent

        AdminSignInEvent.objects.create(
            user=user if getattr(user, "pk", None) else None,
            username=(username or (user.get_username() if user else ""))[:150],
            kind=kind,
            ip_address=client_ip(request),
            user_agent=(request.META.get("HTTP_USER_AGENT", "") or "")[:300],
        )
    except Exception:
        log.exception("Could not record admin sign-in event %s", kind)
