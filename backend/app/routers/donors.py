from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import get_current_user
from app.db.session import get_db
from app.models.blood_request import BloodRequest
from app.models.enums import RequestStatus, ResponseStatus
from app.models.match_notification import MatchNotification
from app.models.user import User
from app.schemas.user import (
    ActiveMatchAlert,
    DonorMeResponse,
    EligibilityInfo,
    ProfileUpdate,
    UserRead,
)
from app.services.eligibility import compute_eligibility

router = APIRouter()


@router.put("/profile", response_model=UserRead)
async def update_profile(
    payload: ProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserRead:
    phone_taken = await db.scalar(
        select(User.id).where(
            User.phone_whatsapp == payload.phone_whatsapp,
            User.id != current_user.id,
        )
    )
    if phone_taken is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This WhatsApp number is already registered",
        )

    eligibility = compute_eligibility(payload.last_donation_date)

    current_user.full_name = payload.full_name
    current_user.age = payload.age
    current_user.phone_whatsapp = payload.phone_whatsapp
    current_user.blood_group = payload.blood_group
    current_user.city = payload.city
    current_user.last_donation_date = payload.last_donation_date
    current_user.eligibility_status = eligibility.status
    current_user.next_eligible_date = eligibility.next_eligible_date

    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Unable to update profile due to a conflicting value",
        ) from exc

    await db.refresh(current_user)
    return UserRead.model_validate(current_user)


@router.get("/me", response_model=DonorMeResponse)
async def get_my_profile(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DonorMeResponse:
    eligibility = compute_eligibility(current_user.last_donation_date)

    if (
        current_user.eligibility_status != eligibility.status
        or current_user.next_eligible_date != eligibility.next_eligible_date
    ):
        current_user.eligibility_status = eligibility.status
        current_user.next_eligible_date = eligibility.next_eligible_date
        await db.commit()
        await db.refresh(current_user)

    alert_stmt = (
        select(MatchNotification, BloodRequest)
        .join(BloodRequest, MatchNotification.request_id == BloodRequest.id)
        .where(
            MatchNotification.donor_id == current_user.id,
            MatchNotification.response_status == ResponseStatus.PENDING,
            BloodRequest.status == RequestStatus.OPEN,
        )
        .order_by(MatchNotification.notified_at.desc())
    )
    rows = (await db.execute(alert_stmt)).all()

    alerts = [
        ActiveMatchAlert(
            notification_id=notification.id,
            request_id=blood_request.id,
            patient_name=blood_request.patient_name,
            blood_group=blood_request.blood_group,
            hospital_name=blood_request.hospital_name,
            city=blood_request.city,
            urgency=blood_request.urgency,
            notified_at=notification.notified_at,
        )
        for notification, blood_request in rows
    ]

    return DonorMeResponse(
        profile=UserRead.model_validate(current_user),
        eligibility=EligibilityInfo(
            status=eligibility.status,
            is_eligible=eligibility.is_eligible,
            next_eligible_date=eligibility.next_eligible_date,
            days_until_eligible=eligibility.days_until_eligible,
        ),
        active_alerts=alerts,
    )
