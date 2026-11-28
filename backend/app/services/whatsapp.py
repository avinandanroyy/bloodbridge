import logging
import re
import uuid

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)


def _mask_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) <= 4:
        return "****"
    return f"{'*' * (len(digits) - 4)}{digits[-4:]}"


def _normalize_whatsapp_to(phone: str) -> str:
    phone = (phone or "").strip()
    if phone.lower().startswith("whatsapp:"):
        phone = phone.split(":", 1)[1]
    return phone


async def send_whatsapp_message(to_phone: str, body: str) -> str:

    to_phone = _normalize_whatsapp_to(to_phone)

    if settings.mock_external_apis:
        message_id = f"mock-wa-{uuid.uuid4().hex[:16]}"
        logger.info(
            "MOCK WhatsApp send | to=%s | id=%s | body=%r",
            _mask_phone(to_phone),
            message_id,
            body,
        )
        return message_id

    provider = settings.whatsapp_provider.lower()
    if provider == "twilio":
        return await _send_via_twilio(to_phone, body)
    if provider == "meta":
        return await _send_via_meta(to_phone, body)
    raise ValueError(f"Unsupported WHATSAPP_PROVIDER: {settings.whatsapp_provider}")


async def _send_via_twilio(to_phone: str, body: str) -> str:
    if not settings.twilio_account_sid or not settings.twilio_auth_token:
        raise RuntimeError("Twilio credentials are not configured")

    url = (
        f"{settings.twilio_api_base}/Accounts/"
        f"{settings.twilio_account_sid}/Messages.json"
    )
    data = {
        "From": settings.twilio_whatsapp_from,
        "To": f"whatsapp:{to_phone}",
        "Body": body,
    }

    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.post(
            url,
            data=data,
            auth=(settings.twilio_account_sid, settings.twilio_auth_token),
        )
        response.raise_for_status()
        payload = response.json()

    return payload.get("sid", "")


async def _send_via_meta(to_phone: str, body: str) -> str:
    if not settings.meta_whatsapp_token or not settings.meta_whatsapp_phone_number_id:
        raise RuntimeError("Meta WhatsApp credentials are not configured")

    url = (
        f"{settings.meta_graph_base}/"
        f"{settings.meta_whatsapp_phone_number_id}/messages"
    )
    headers = {
        "Authorization": f"Bearer {settings.meta_whatsapp_token}",
        "Content-Type": "application/json",
    }
    payload = {
        "messaging_product": "whatsapp",
        "to": re.sub(r"\D", "", to_phone),
        "type": "text",
        "text": {"body": body},
    }

    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.post(url, headers=headers, json=payload)
        response.raise_for_status()
        data = response.json()

    messages = data.get("messages") or []
    return messages[0].get("id", "") if messages else ""
