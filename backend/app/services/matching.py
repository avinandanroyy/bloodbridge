import logging
import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.session import async_session_factory
from app.models.blood_request import BloodRequest
from app.models.enums import BloodGroup, EligibilityStatus, ResponseStatus
from app.models.match_notification import MatchNotification
from app.models.user import User
from app.services.whatsapp import send_whatsapp_message

logger = logging.getLogger(__name__)


async def find_matching_donors(
    db: AsyncSession,
    blood_group: BloodGroup,
    city: str,
    exclude_user_id: uuid.UUID,
    limit: int | None = None,
) -> list[User]:

    stmt = (
        select(User)
        .where(
            User.eligibility_status == EligibilityStatus.READY,
            User.blood_group == blood_group,
            func.lower(User.city) == city.strip().lower(),
            User.phone_whatsapp.is_not(None),
            User.id != exclude_user_id,
        )
        .order_by(User.last_donation_date.asc().nullsfirst())
        .limit(limit or settings.match_donor_limit)
    )
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def create_match_notifications(
    db: AsyncSession,
    request: BloodRequest,
    donors: list[User],
) -> list[MatchNotification]:

    notifications = [
        MatchNotification(
            request_id=request.id,
            donor_id=donor.id,
            response_status=ResponseStatus.PENDING,
        )
        for donor in donors
    ]
    db.add_all(notifications)
    await db.flush()
    return notifications


async def get_latest_pending_notification(
    db: AsyncSession,
    donor_id: uuid.UUID,
) -> MatchNotification | None:
    stmt = (
        select(MatchNotification)
        .where(
            MatchNotification.donor_id == donor_id,
            MatchNotification.response_status == ResponseStatus.PENDING,
        )
        .order_by(MatchNotification.notified_at.desc(), MatchNotification.id.desc())
        .limit(1)
    )
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def lock_request(
    db: AsyncSession,
    request_id: uuid.UUID,
) -> BloodRequest | None:

    stmt = (
        select(BloodRequest)
        .where(BloodRequest.id == request_id)
        .with_for_update()
    )
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def dispatch_notification_message(
    notification_id: uuid.UUID,
    to_phone: str,
    body: str,
) -> None:

    try:
        external_id = await send_whatsapp_message(to_phone, body)
    except Exception:
        logger.exception(
            "Failed to send WhatsApp message for notification %s", notification_id
        )
        return

    try:
        async with async_session_factory() as session:
            notification = await session.get(MatchNotification, notification_id)
            if notification is not None:
                notification.external_message_id = external_id
                await session.commit()
    except Exception:
        logger.exception(
            "Failed to persist WhatsApp message id for notification %s",
            notification_id,
        )


def build_match_alert(request: BloodRequest) -> str:
    return (
        "BloodBridge alert: a patient needs blood.\n"
        f"Blood group: {request.blood_group.value}\n"
        f"Hospital: {request.hospital_name}\n"
        f"City: {request.city}\n"
        f"Urgency: {request.urgency.value}\n"
        "Reply YES to accept or NO to decline.\n"
        f"Reference: {request.id}"
    )


def build_donor_confirmation(request: BloodRequest, requester: User | None) -> str:
    if requester and requester.phone_whatsapp:
        contact = (
            f"{requester.full_name or 'Requester'} "
            f"({requester.phone_whatsapp})"
        )
    else:
        contact = "Requester contact is not available on BloodBridge"

    return (
        "Thank you for accepting. You have been matched with this request.\n"
        f"Patient: {request.patient_name}\n"
        f"Blood group: {request.blood_group.value}\n"
        f"Hospital: {request.hospital_name}, {request.city}\n"
        f"Requester: {contact}\n"
        "Please coordinate directly as soon as possible."
    )


def build_requester_notification(request: BloodRequest, donor: User) -> str:
    donor_contact = (
        f"{donor.full_name or 'A donor'} ({donor.phone_whatsapp})"
        if donor.phone_whatsapp
        else (donor.full_name or "A donor")
    )
    return (
        "Good news. A donor accepted your blood request.\n"
        f"Patient: {request.patient_name}\n"
        f"Blood group: {request.blood_group.value}\n"
        f"Hospital: {request.hospital_name}, {request.city}\n"
        f"Donor: {donor_contact}\n"
        "Please coordinate directly."
    )


def build_already_matched_message() -> str:
    return (
        "Thank you for responding. Another donor has already accepted this "
        "request, so no further action is needed. We appreciate your willingness "
        "to help."
    )


def build_already_confirmed_message() -> str:
    return (
        "You have already been confirmed as the matched donor for this request. "
        "Please coordinate with the requester using the contact details shared "
        "earlier."
    )
