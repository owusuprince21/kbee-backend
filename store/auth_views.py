"""Account emails sent by the backend in the store's branded template (instead of Firebase's)."""
import logging
from urllib.parse import parse_qs, urlencode, urlsplit

from django.conf import settings
from django.core.cache import cache
from django.core.validators import validate_email
from django.core.exceptions import ValidationError
from rest_framework import status
from rest_framework.decorators import api_view, authentication_classes, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from kbee.authentication import firebase_app_ready
from .emails import send_verification_email

log = logging.getLogger(__name__)

# One email per address per minute, at most 6 per address per day.
PER_MINUTE_KEY = "verify-email:min:{}"
PER_DAY_KEY = "verify-email:day:{}"
DAY_LIMIT = 6


def verification_url(firebase_link: str, email: str) -> str:
    """Firebase's link points at its own hosted page; send people to ours instead
    (/auth/action on the storefront), carrying the same one-time code."""
    query = parse_qs(urlsplit(firebase_link).query)
    code = (query.get("oobCode") or [""])[0]
    base = getattr(settings, "FRONTEND_BASE_URL", "").rstrip("/")
    if not code or not base:
        return firebase_link
    return f"{base}/auth/action?{urlencode({'mode': 'verifyEmail', 'oobCode': code, 'email': email})}"


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([])
def send_verification(request):
    """
    POST {"email": "..."} -> emails a verification link to an unverified email/password account.
    Always answers the same way, so it never reveals whether an account exists.
    """
    email = str((request.data or {}).get("email") or "").strip().lower()
    try:
        validate_email(email)
    except ValidationError:
        return Response({"detail": "Enter a valid email address."}, status=status.HTTP_400_BAD_REQUEST)

    generic = Response({"detail": "If an unverified account uses this email, a verification link is on its way."})

    minute_key, day_key = PER_MINUTE_KEY.format(email), PER_DAY_KEY.format(email)
    if cache.get(minute_key):
        return Response({"detail": "Please wait a minute before asking for another email."}, status=status.HTTP_429_TOO_MANY_REQUESTS)
    sent_today = cache.get(day_key, 0)
    if sent_today >= DAY_LIMIT:
        return Response({"detail": "Too many verification emails today. Please try again tomorrow."}, status=status.HTTP_429_TOO_MANY_REQUESTS)

    if not firebase_app_ready():
        return Response({"detail": "Sign-in is not configured."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

    from firebase_admin import auth as firebase_auth

    try:
        user = firebase_auth.get_user_by_email(email)
    except firebase_auth.UserNotFoundError:
        return generic
    except Exception:
        log.exception("Could not look up %s in Firebase", email)
        return Response({"detail": "Could not send the email right now. Please try again."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

    has_password = any(p.provider_id == "password" for p in (user.provider_data or []))
    if user.email_verified or not has_password or user.disabled:
        return generic

    try:
        link = firebase_auth.generate_email_verification_link(email)
    except Exception:
        log.exception("Could not create a verification link for %s", email)
        return Response({"detail": "Could not send the email right now. Please try again."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

    if not send_verification_email(email, verification_url(link, email), user.display_name or ""):
        return Response({"detail": "Could not send the email right now. Please try again."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

    cache.set(minute_key, 1, 60)
    cache.set(day_key, sent_today + 1, 60 * 60 * 24)
    return generic
