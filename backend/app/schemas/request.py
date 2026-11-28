import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import (
    BloodGroup,
    RequestStatus,
    ResponseStatus,
    Urgency,
)


class BloodRequestCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    patient_name: str = Field(min_length=2, max_length=255)
    blood_group: BloodGroup
    hospital_name: str = Field(min_length=2, max_length=255)
    city: str = Field(min_length=2, max_length=120)
    urgency: Urgency = Urgency.NORMAL


class MatchNotificationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    donor_id: uuid.UUID
    response_status: ResponseStatus
    notified_at: datetime
    responded_at: datetime | None = None


class BloodRequestRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    requester_id: uuid.UUID
    patient_name: str
    blood_group: BloodGroup
    hospital_name: str
    city: str
    urgency: Urgency
    status: RequestStatus
    matched_donor_id: uuid.UUID | None = None
    created_at: datetime
    notifications: list[MatchNotificationRead] = Field(default_factory=list)


class BloodRequestCreateResponse(BaseModel):
    request: BloodRequestRead
    notified_donors: int
