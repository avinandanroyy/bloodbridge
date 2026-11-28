import uuid
from datetime import date, datetime, timezone

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Index,
    SmallInteger,
    String,
    func,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import BloodGroup, EligibilityStatus, pg_enum


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        Index("ix_users_blood_group", "blood_group"),
        Index("ix_users_city", "city"),
        Index("ix_users_eligibility_status", "eligibility_status"),
        Index("ix_users_next_eligible_date", "next_eligible_date"),
        Index(
            "ix_users_matching",
            "blood_group",
            "city",
            "eligibility_status",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False)
    full_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    phone_whatsapp: Mapped[str | None] = mapped_column(
        String(20), unique=True, nullable=True
    )
    age: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    blood_group: Mapped[BloodGroup | None] = mapped_column(
        pg_enum(BloodGroup, "blood_group_enum"), nullable=True
    )
    city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    last_donation_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    eligibility_status: Mapped[EligibilityStatus] = mapped_column(
        pg_enum(EligibilityStatus, "eligibility_status_enum"),
        nullable=False,
        default=EligibilityStatus.READY,
        server_default=EligibilityStatus.READY.value,
    )
    next_eligible_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    is_google_verified: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    is_aadhaar_verified: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    ekyc_reference_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
    )
