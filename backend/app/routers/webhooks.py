import logging
from datetime import datetime, timezone

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Request,
    status,
)
from fastapi.responses import PlainTextResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.session import get_db
from app.models.enums import RequestStatus, ResponseStatus
from app.models.match_notification import MatchNotification
from app.models.user import User
from app.services.matching import (
    build_already_confirmed_message,
    build_already_matched_message,
    build_donor_confirmation,
    build_requester_notification,
    get_latest_pending_notification,
    lock_request,
)
from app.services.whatsapp import send_whatsapp_message

logger = logging.getLogger(__name__)

router = APIRouter()

ACCEPT_WORDS = {"YES", "Y", "ACCEPT", "ACCEPTED"}
DECLINE_WORDS = {"NO", "N", "DECLINE", "DECLINED"}

HELP_MESSAGE = "Reply YES to accept the blood request or NO to decline."


def _normalize_phone(raw: str) -> str:
    phone = (raw or "").strip()
    if phone.lower().startswith("whatsapp:"):
        phone = phone.split(":", 1)[1].strip()
    if phone and not phone.startswith("+"):
        phone = f"+{phone}"
    return phone


async def _parse_incoming(request: Request) -> tuple[str, str, str | None] | None:
    content_type = request.headers.get("content-type", "")

    if "application/json" in content_type:
        try:
            data = await request.json()
        except ValueError:
            return None
        return _parse_meta_payload(data)

    try:
        form = await request.form()
    except Exception:
        return None

    from_number = form.get("From")
    body = form.get("Body")
    if not from_number or body is None:
        return None
    return str(from_number), str(body), form.get("MessageSid")


def _parse_meta_payload(data: dict) -> tuple[str, str, str | None] | None:
    try:
        entry = data["entry"][0]
        change = entry["changes"][0]
        value = change["value"]
        messages = value.get("messages") or []
        if not messages:
            return None
        message = messages[0]
        if message.get("type") != "text":
            return None
        from_number = message.get("from")
        body = (message.get("text") or {}).get("body")
        if not from_number or body is None:
            return None
        return str(from_number), str(body), message.get("id")
    except (KeyError, IndexError, TypeError, AttributeError):
        return None


async def _handle_accept(
    db: AsyncSession,
    notification: MatchNotification,
    donor: User,
    background_tasks: BackgroundTasks,
) -> None:
    blood_request = await lock_request(db, notification.request_id)
    if blood_request is None:
        await db.rollback()
        return

    await db.refresh(notification)
    if notification.response_status != ResponseStatus.PENDING:
        await db.rollback()
        return

    now = datetime.now(timezone.utc)

    if blood_request.status == RequestStatus.OPEN:
        blood_request.status = RequestStatus.MATCHED
        blood_request.matched_donor_id = donor.id
        notification.response_status = ResponseStatus.ACCEPTED
        notification.responded_at = now
        await db.commit()

        requester = await db.get(User, blood_request.requester_id)

        background_tasks.add_task(
            send_whatsapp_message,
            donor.phone_whatsapp,
            build_donor_confirmation(blood_request, requester),
        )
        if requester is not None and requester.phone_whatsapp:
            background_tasks.add_task(
                send_whatsapp_message,
                requester.phone_whatsapp,
                build_requester_notification(blood_request, donor),
            )

        logger.info(
            "Blood request %s matched to donor %s",
            blood_request.id,
            donor.id,
        )
        return

    if (
        blood_request.status == RequestStatus.MATCHED
        and blood_request.matched_donor_id == donor.id
    ):
        notification.response_status = ResponseStatus.ACCEPTED
        notification.responded_at = now
        await db.commit()
        background_tasks.add_task(
            send_whatsapp_message,
            donor.phone_whatsapp,
            build_already_confirmed_message(),
        )
        return

    notification.response_status = ResponseStatus.DECLINED
    notification.responded_at = now
    await db.commit()
    background_tasks.add_task(
        send_whatsapp_message,
        donor.phone_whatsapp,
        build_already_matched_message(),
    )


async def _handle_decline(
    db: AsyncSession,
    notification: MatchNotification,
    donor: User,
    background_tasks: BackgroundTasks,
) -> None:
    await db.refresh(notification)
    if notification.response_status != ResponseStatus.PENDING:
        await db.rollback()
        return

    notification.response_status = ResponseStatus.DECLINED
    notification.responded_at = datetime.now(timezone.utc)
    await db.commit()

    background_tasks.add_task(
        send_whatsapp_message,
        donor.phone_whatsapp,
        "Thank you for letting us know. We will look for another donor.",
    )


@router.get("/")
async def verify_whatsapp_webhook(request: Request) -> PlainTextResponse:
    params = request.query_params
    mode = params.get("hub.mode")
    token = params.get("hub.verify_token")
    challenge = params.get("hub.challenge", "")

    if mode == "subscribe" and token == settings.meta_whatsapp_verify_token:
        return PlainTextResponse(challenge)

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Webhook verification failed",
    )


@router.post("/")
async def receive_whatsapp_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    parsed = await _parse_incoming(request)
    if parsed is None:
        return {"status": "ignored"}

    raw_phone, text, _provider_message_id = parsed
    phone = _normalize_phone(raw_phone)
    reply = text.strip().upper()

    donor = await db.scalar(select(User).where(User.phone_whatsapp == phone))
    if donor is None:
        logger.info("WhatsApp reply received from an unknown sender; ignoring")
        return {"status": "ignored"}

    notification = await get_latest_pending_notification(db, donor.id)
    if notification is None:
        background_tasks.add_task(
            send_whatsapp_message,
            phone,
            "There is no active blood request waiting for your response.",
        )
        return {"status": "ok"}

    if reply in ACCEPT_WORDS:
        await _handle_accept(db, notification, donor, background_tasks)
    elif reply in DECLINE_WORDS:
        await _handle_decline(db, notification, donor, background_tasks)
    else:
        background_tasks.add_task(send_whatsapp_message, phone, HELP_MESSAGE)

    return {"status": "ok"}
