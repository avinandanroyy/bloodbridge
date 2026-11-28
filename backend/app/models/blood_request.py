import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Index, String, func
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import BloodGroup, RequestStatus, Urgency, pg_enum


class BloodRequest(Base):
    __tablename__ = "blood_requests"
    __table_args__ = (
        Index("ix_blood_requests_status_created", "status", "created_at"),
        Index("ix_blood_requests_group_city", "blood_group", "city"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    requester_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    patient_name: Mapped[str] = mapped_column(String(255), nullable=False)
    blood_group: Mapped[BloodGroup] = mapped_column(
        pg_enum(BloodGroup, "blood_group_enum"), nullable=False
    )
    hospital_name: Mapped[str] = mapped_column(String(255), nullable=False)
    city: Mapped[str] = mapped_column(String(120), nullable=False)
    urgency: Mapped[Urgency] = mapped_column(
        pg_enum(Urgency, "urgency_enum"),
        nullable=False,
        default=Urgency.NORMAL,
        server_default=Urgency.NORMAL.value,
    )
    status: Mapped[RequestStatus] = mapped_column(
        pg_enum(RequestStatus, "request_status_enum"),
        nullable=False,
        default=RequestStatus.OPEN,
        server_default=RequestStatus.OPEN.value,
        index=True,
    )
    matched_donor_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
    )
