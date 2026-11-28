from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.enums import EligibilityStatus
from app.models.user import User


@dataclass(frozen=True)
class EligibilityResult:
    status: EligibilityStatus
    next_eligible_date: date | None
    days_until_eligible: int
    is_eligible: bool


def compute_eligibility(
    last_donation_date: date | None,
    today: date | None = None,
    cooldown_days: int | None = None,
) -> EligibilityResult:

    cooldown = cooldown_days or settings.donor_cooldown_days
    reference = today or date.today()

    if last_donation_date is None:
        return EligibilityResult(
            status=EligibilityStatus.READY,
            next_eligible_date=None,
            days_until_eligible=0,
            is_eligible=True,
        )

    next_eligible = last_donation_date + timedelta(days=cooldown)
    if next_eligible <= reference:
        return EligibilityResult(
            status=EligibilityStatus.READY,
            next_eligible_date=None,
            days_until_eligible=0,
            is_eligible=True,
        )

    return EligibilityResult(
        status=EligibilityStatus.COOLING_DOWN,
        next_eligible_date=next_eligible,
        days_until_eligible=(next_eligible - reference).days,
        is_eligible=False,
    )


async def refresh_expired_eligibility(db: AsyncSession) -> int:

    today = date.today()
    result = await db.execute(
        update(User)
        .where(
            User.eligibility_status == EligibilityStatus.COOLING_DOWN,
            User.next_eligible_date.is_not(None),
            User.next_eligible_date <= today,
        )
        .values(
            eligibility_status=EligibilityStatus.READY,
            next_eligible_date=None,
        )
    )
    await db.flush()
    return result.rowcount or 0
