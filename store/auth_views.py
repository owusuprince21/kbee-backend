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
from .emails import send_password_reset_email, send_verification_email

log = logging.getLogger(__name__)

# One email per address per minute, at most 6 per address per day (per kind of email).
DAY_LIMIT = 6


def _limited(kind: str, email: str):
    """None when sending is allowed, otherwise the 429 response to return."""
    if cache.get(f"{kind}:min:{email}"):
        return Response({"detail": "Please wait a minute before asking for another email."}, status=status.HTTP_429_TOO_MANY_REQUESTS)
    if cache.get(f"{kind}:day:{email}", 0) >= DAY_LIMIT:
        return Response({"detail": "Too many emails requested today. Please try again tomorrow."}, status=status.HTTP_429_TOO_MANY_REQUESTS)
    return None


def _count_send(kind: str, email: str):
    cache.set(f"{kind}:min:{email}", 1, 60)
    cache.set(f"{kind}:day:{email}", cache.get(f"{kind}:day:{email}", 0) + 1, 60 * 60 * 24)


def action_url(firebase_link: str, email: str, mode: str) -> str:
    """Firebase's link points at its own hosted page; send people to ours instead
    (/auth/action on the storefront), carrying the same one-time code."""
    query = parse_qs(urlsplit(firebase_link).query)
    code = (query.get("oobCode") or [""])[0]
    base = getattr(settings, "FRONTEND_BASE_URL", "").rstrip("/")
    if not code or not base:
        return firebase_link
    return f"{base}/auth/action?{urlencode({'mode': mode, 'oobCode': code, 'email': email})}"


def verification_url(firebase_link: str, email: str) -> str:
    return action_url(firebase_link, email, "verifyEmail")


def _valid_email(request):
    email = str((request.data or {}).get("email") or "").strip().lower()
    try:
        validate_email(email)
    except ValidationError:
        return None
    return email


UNAVAILABLE = {"detail": "Could not send the email right now. Please try again."}


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([])
def send_verification(request):
    """
    POST {"email": "..."} -> emails a verification link to an unverified email/password account.
    Always answers the same way, so it never reveals whether an account exists.
    """
    email = _valid_email(request)
    if not email:
        return Response({"detail": "Enter a valid email address."}, status=status.HTTP_400_BAD_REQUEST)

    generic = Response({"detail": "If an unverified account uses this email, a verification link is on its way."})
    blocked = _limited("verify-email", email)
    if blocked:
        return blocked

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

    _count_send("verify-email", email)
    return generic


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([])
def send_password_reset(request):
    """
    POST {"email": "..."} -> branded "reset your password" email for an email/password account.
    Google-only accounts get a short note to use "Continue with Google" instead.
    Always answers the same way, so it never reveals whether an account exists.
    """
    email = _valid_email(request)
    if not email:
        return Response({"detail": "Enter a valid email address."}, status=status.HTTP_400_BAD_REQUEST)

    generic = Response({"detail": "If an account uses this email, a password reset link is on its way."})
    blocked = _limited("password-reset", email)
    if blocked:
        return blocked

    if not firebase_app_ready():
        return Response({"detail": "Sign-in is not configured."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

    from firebase_admin import auth as firebase_auth

    try:
        user = firebase_auth.get_user_by_email(email)
    except firebase_auth.UserNotFoundError:
        return generic
    except Exception:
        log.exception("Could not look up %s in Firebase", email)
        return Response(UNAVAILABLE, status=status.HTTP_503_SERVICE_UNAVAILABLE)
    if user.disabled:
        return generic

    has_password = any(p.provider_id == "password" for p in (user.provider_data or []))
    if has_password:
        try:
            link = firebase_auth.generate_password_reset_link(email)
        except Exception:
            log.exception("Could not create a password reset link for %s", email)
            return Response(UNAVAILABLE, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        ok = send_password_reset_email(email, action_url(link, email, "resetPassword"), user.display_name or "")
    else:
        ok = send_password_reset_email(email, "", user.display_name or "", google_only=True)

    if not ok:
        return Response(UNAVAILABLE, status=status.HTTP_503_SERVICE_UNAVAILABLE)
    _count_send("password-reset", email)
    return generic
