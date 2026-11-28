from collections import defaultdict
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import get_current_user
from app.db.session import get_db
from app.models.blood_request import BloodRequest
from app.models.enums import RequestStatus
from app.models.match_notification import MatchNotification
from app.models.user import User
from app.schemas.request import (
    BloodRequestCreate,
    BloodRequestCreateResponse,
    BloodRequestRead,
    MatchNotificationRead,
)
from app.services.eligibility import refresh_expired_eligibility
from app.services.matching import (
    build_match_alert,
    create_match_notifications,
    dispatch_notification_message,
    find_matching_donors,
)

router = APIRouter()


def _serialize_request(
    request: BloodRequest,
    notifications: list[MatchNotification],
) -> BloodRequestRead:
    return BloodRequestRead(
        id=request.id,
        requester_id=request.requester_id,
        patient_name=request.patient_name,
        blood_group=request.blood_group,
        hospital_name=request.hospital_name,
        city=request.city,
        urgency=request.urgency,
        status=request.status,
        matched_donor_id=request.matched_donor_id,
        created_at=request.created_at,
        notifications=[
            MatchNotificationRead.model_validate(notification)
            for notification in notifications
        ],
    )


@router.post(
    "/",
    response_model=BloodRequestCreateResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_blood_request(
    payload: BloodRequestCreate,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> BloodRequestCreateResponse:
    await refresh_expired_eligibility(db)

    blood_request = BloodRequest(
        requester_id=current_user.id,
        patient_name=payload.patient_name,
        blood_group=payload.blood_group,
        hospital_name=payload.hospital_name,
        city=payload.city,
        urgency=payload.urgency,
        status=RequestStatus.OPEN,
    )
    db.add(blood_request)
    await db.flush()

    donors = await find_matching_donors(
        db,
        blood_group=payload.blood_group,
        city=payload.city,
        exclude_user_id=current_user.id,
    )
    notifications = await create_match_notifications(db, blood_request, donors)

    await db.commit()
    await db.refresh(blood_request)

    message = build_match_alert(blood_request)
    for notification, donor in zip(notifications, donors):
        if donor.phone_whatsapp:
            background_tasks.add_task(
                dispatch_notification_message,
                notification.id,
                donor.phone_whatsapp,
                message,
            )

    return BloodRequestCreateResponse(
        request=_serialize_request(blood_request, notifications),
        notified_donors=len(notifications),
    )


@router.get("/my-requests", response_model=list[BloodRequestRead])
async def list_my_requests(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[BloodRequestRead]:
    request_stmt = (
        select(BloodRequest)
        .where(BloodRequest.requester_id == current_user.id)
        .order_by(BloodRequest.created_at.desc())
    )
    requests = list((await db.execute(request_stmt)).scalars().all())

    if not requests:
        return []

    request_ids: list[UUID] = [request.id for request in requests]
    notification_stmt = (
        select(MatchNotification)
        .where(MatchNotification.request_id.in_(request_ids))
        .order_by(MatchNotification.notified_at.asc())
    )
    notifications = list((await db.execute(notification_stmt)).scalars().all())

    grouped: dict[UUID, list[MatchNotification]] = defaultdict(list)
    for notification in notifications:
        grouped[notification.request_id].append(notification)

    return [
        _serialize_request(request, grouped[request.id])
        for request in requests
    ]
