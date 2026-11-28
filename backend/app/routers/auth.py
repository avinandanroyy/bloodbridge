import logging

import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import create_access_token, get_current_user
from app.db.session import get_db
from app.models.enums import EligibilityStatus
from app.models.user import User
from app.schemas.auth import (
    EkycInitiateRequest,
    EkycInitiateResponse,
    EkycVerifyRequest,
    EkycVerifyResponse,
    GoogleAuthRequest,
    TokenResponse,
)
from app.schemas.user import UserRead
from app.services.ekyc import EkycError, initiate_ekyc, verify_ekyc

logger = logging.getLogger(__name__)

router = APIRouter()


def _mock_google_claims(id_token: str) -> dict:

    email = "dev.donor@example.com"
    full_name = "Dev Donor"

    if id_token.startswith("mock:"):
        parts = id_token.split(":", 2)
        if len(parts) >= 2 and parts[1].strip():
            email = parts[1].strip()
        if len(parts) == 3 and parts[2].strip():
            full_name = parts[2].strip()

    return {
        "email": email,
        "name": full_name,
        "sub": f"mock-{email}",
        "email_verified": True,
    }


async def _verify_google_id_token(id_token: str) -> dict:
    if settings.mock_external_apis:
        return _mock_google_claims(id_token)

    if not settings.google_client_id:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google OAuth is not configured",
        )

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(
                settings.google_tokeninfo_url,
                params={"id_token": id_token},
            )
    except httpx.HTTPError as exc:
        logger.warning("Google token verification request failed: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to reach Google for token verification",
        ) from exc

    if response.status_code != 200:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Google ID token",
        )

    claims = response.json()

    if claims.get("aud") != settings.google_client_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Google token audience mismatch",
        )

    if str(claims.get("email_verified", "")).lower() not in {"true", "1"}:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Google email is not verified",
        )

    if not claims.get("email"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Google token does not contain an email",
        )

    return claims


@router.post("/google", response_model=TokenResponse)
async def google_login(
    payload: GoogleAuthRequest,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    claims = await _verify_google_id_token(payload.id_token)
    email = str(claims["email"]).strip().lower()
    full_name = claims.get("name")

    user = await db.scalar(select(User).where(func.lower(User.email) == email))

    if user is None:
        user = User(
            email=email,
            full_name=full_name,
            is_google_verified=True,
            eligibility_status=EligibilityStatus.READY,
        )
        db.add(user)
        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()
            user = await db.scalar(
                select(User).where(func.lower(User.email) == email)
            )
            if user is None:
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="Unable to create user account",
                )
        else:
            await db.refresh(user)
    else:
        user.is_google_verified = True
        if not user.full_name and full_name:
            user.full_name = full_name
        await db.commit()
        await db.refresh(user)

    access_token = create_access_token(user.id)
    return TokenResponse(
        access_token=access_token,
        user=UserRead.model_validate(user),
    )


@router.post("/ekyc/initiate", response_model=EkycInitiateResponse)
async def ekyc_initiate(
    payload: EkycInitiateRequest,
    current_user: User = Depends(get_current_user),
) -> EkycInitiateResponse:
    try:
        reference_id = await initiate_ekyc(payload.aadhaar_number)
    except EkycError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc

    return EkycInitiateResponse(
        reference_id=reference_id,
        message="OTP sent to the Aadhaar-linked mobile number",
    )


@router.post("/ekyc/verify", response_model=EkycVerifyResponse)
async def ekyc_verify(
    payload: EkycVerifyRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> EkycVerifyResponse:
    try:
        verified = await verify_ekyc(payload.reference_id, payload.otp)
    except EkycError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc

    if not verified:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired OTP",
        )

    current_user.is_aadhaar_verified = True
    current_user.ekyc_reference_id = payload.reference_id
    await db.commit()
    await db.refresh(current_user)

    return EkycVerifyResponse(
        verified=True,
        reference_id=payload.reference_id,
        message="Aadhaar verified successfully",
    )
