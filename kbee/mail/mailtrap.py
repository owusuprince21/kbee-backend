"""
Django email backend for the Mailtrap Email Sending API.

    POST https://send.api.mailtrap.io/api/send
    Api-Token: <MAILTRAP_API_TOKEN>

Any EmailMessage / EmailMultiAlternatives sent through Django (send_mail,
msg.send(), ...) is converted to Mailtrap's JSON payload, including the HTML
alternative and file attachments.

Mailtrap-specific options can be set on a message before sending:
    msg.mailtrap_category = "order-receipt"          # groups stats in Mailtrap
    msg.mailtrap_custom_variables = {"order": "KB-1"}  # string values only
"""
from __future__ import annotations

import base64
import logging
import mimetypes
from email.mime.base import MIMEBase
from email.utils import getaddresses, parseaddr

import requests
from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend

log = logging.getLogger(__name__)

DEFAULT_API_URL = "https://send.api.mailtrap.io/api/send"
USER_AGENT = "kbee-backend/1.0 (+django mailtrap backend)"


class MailtrapAPIError(Exception):
    def __init__(self, status: int, errors: list[str]):
        self.status = status
        self.errors = errors
        super().__init__(f"Mailtrap API {status}: {'; '.join(errors) or 'unknown error'}")


def _address(value: str) -> dict:
    name, email = parseaddr(value)
    out = {"email": email}
    if name:
        out["name"] = name
    return out


def _addresses(values) -> list[dict]:
    return [_address(f"{n} <{e}>" if n else e) for n, e in getaddresses(list(values or [])) if e]


class MailtrapAPIBackend(BaseEmailBackend):
    def __init__(self, fail_silently=False, api_token=None, api_url=None, timeout=None, **kwargs):
        super().__init__(fail_silently=fail_silently, **kwargs)
        self.api_token = api_token or getattr(settings, "MAILTRAP_API_TOKEN", "")
        self.api_url = api_url or getattr(settings, "MAILTRAP_API_URL", "") or DEFAULT_API_URL
        self.timeout = timeout or getattr(settings, "MAILTRAP_TIMEOUT", 20)
        self.session = None

    def open(self):
        if self.session is None:
            self.session = requests.Session()
            self.session.headers.update({
                "Api-Token": self.api_token,
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": USER_AGENT,
            })
            return True
        return False

    def close(self):
        if self.session is not None:
            self.session.close()
            self.session = None

    def send_messages(self, email_messages):
        if not email_messages:
            return 0
        if not self.api_token:
            if not self.fail_silently:
                raise MailtrapAPIError(0, ["MAILTRAP_API_TOKEN is not set"])
            return 0

        created = self.open()
        sent = 0
        try:
            for message in email_messages:
                try:
                    if self._send(message):
                        sent += 1
                except Exception:
                    if not self.fail_silently:
                        raise
                    log.exception("Mailtrap send failed")
        finally:
            if created:
                self.close()
        return sent

    # ------------------------------------------------------------------
    def build_payload(self, message) -> dict:
        from_email = message.from_email or settings.DEFAULT_FROM_EMAIL
        payload: dict = {
            "from": _address(from_email),
            "subject": message.subject or "(no subject)",
        }
        if message.to:
            payload["to"] = _addresses(message.to)
        if message.cc:
            payload["cc"] = _addresses(message.cc)
        if message.bcc:
            payload["bcc"] = _addresses(message.bcc)
        if message.reply_to:
            payload["reply_to"] = _address(message.reply_to[0])

        text = message.body or ""
        html = ""
        if message.content_subtype == "html":
            html, text = text, ""
        for content, mimetype in getattr(message, "alternatives", []) or []:
            if mimetype == "text/html":
                html = content
        if text:
            payload["text"] = text
        if html:
            payload["html"] = html

        attachments = [self._attachment(a) for a in message.attachments]
        attachments = [a for a in attachments if a]
        if attachments:
            payload["attachments"] = attachments

        headers = {k: str(v) for k, v in (message.extra_headers or {}).items()}
        if headers:
            payload["headers"] = headers

        category = getattr(message, "mailtrap_category", "") or getattr(settings, "MAILTRAP_DEFAULT_CATEGORY", "")
        if category:
            payload["category"] = str(category)[:255]
        custom = getattr(message, "mailtrap_custom_variables", None)
        if custom:
            payload["custom_variables"] = {str(k): str(v) for k, v in custom.items()}
        return payload

    @staticmethod
    def _attachment(att) -> dict | None:
        if isinstance(att, MIMEBase):
            content = att.get_payload(decode=True) or b""
            filename = att.get_filename() or "attachment"
            mimetype = att.get_content_type()
        else:
            # (filename, content, mimetype) tuple, or Django's EmailAttachment namedtuple
            filename, content = att[0], att[1]
            mimetype = att[2] if len(att) > 2 else None
            mimetype = mimetype or mimetypes.guess_type(filename or "")[0] or "application/octet-stream"
        if content is None:
            return None
        if isinstance(content, str):
            content = content.encode("utf-8")
        return {
            "content": base64.b64encode(content).decode("ascii"),
            "filename": filename or "attachment",
            "type": mimetype,
            "disposition": "attachment",
        }

    def _send(self, message) -> bool:
        if not message.recipients():
            return False
        payload = self.build_payload(message)
        response = self.session.post(self.api_url, json=payload, timeout=self.timeout)
        try:
            body = response.json()
        except ValueError:
            body = {}
        if response.status_code == 200 and body.get("success"):
            message.mailtrap_message_ids = body.get("message_ids", [])
            log.info("Mailtrap sent %r to %s (%s)", message.subject, message.recipients(), message.mailtrap_message_ids)
            return True
        errors = body.get("errors") or [response.text[:300]]
        raise MailtrapAPIError(response.status_code, [str(e) for e in errors])
