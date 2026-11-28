import logging
import uuid

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)


class EkycError(Exception):
    pass


async def initiate_ekyc(aadhaar_number: str) -> str:

    if settings.mock_external_apis:
        reference_id = f"mock-ekyc-{uuid.uuid4().hex}"
        logger.info(
            "MOCK eKYC initiate | aadhaar=<redacted> | reference_id=%s",
            reference_id,
        )
        return reference_id

    if not settings.ekyc_base_url:
        raise EkycError("eKYC provider is not configured")

    url = f"{settings.ekyc_base_url.rstrip('/')}/v1/ekyc/initiate"
    headers = _auth_headers()
    payload = {
        "aadhaar_number": aadhaar_number,
        "client_id": settings.ekyc_client_id,
    }

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(url, json=payload, headers=headers)
            response.raise_for_status()
            data = response.json()
    except httpx.HTTPError as exc:
        logger.warning("eKYC initiate failed: %s", exc)
        raise EkycError("Unable to initiate Aadhaar eKYC") from exc

    reference_id = data.get("reference_id") or data.get("transaction_id")
    if not reference_id:
        raise EkycError("eKYC provider did not return a reference id")

    return str(reference_id)


async def verify_ekyc(reference_id: str, otp: str) -> bool:

    if settings.mock_external_apis:
        verified = otp == settings.ekyc_mock_otp
        logger.info(
            "MOCK eKYC verify | reference_id=%s | verified=%s",
            reference_id,
            verified,
        )
        return verified

    if not settings.ekyc_base_url:
        raise EkycError("eKYC provider is not configured")

    url = f"{settings.ekyc_base_url.rstrip('/')}/v1/ekyc/verify"
    headers = _auth_headers()
    payload = {
        "reference_id": reference_id,
        "otp": otp,
        "client_id": settings.ekyc_client_id,
    }

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(url, json=payload, headers=headers)
            response.raise_for_status()
            data = response.json()
    except httpx.HTTPError as exc:
        logger.warning("eKYC verify failed for reference %s: %s", reference_id, exc)
        raise EkycError("Unable to verify Aadhaar OTP") from exc

    return bool(data.get("verified") or data.get("success"))


def _auth_headers() -> dict[str, str]:
    headers = {"Content-Type": "application/json"}
    if settings.ekyc_api_key:
        headers["Authorization"] = f"Bearer {settings.ekyc_api_key}"
    return headers
