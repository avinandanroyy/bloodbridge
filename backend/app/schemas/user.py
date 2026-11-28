import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.models.enums import BloodGroup, EligibilityStatus, Urgency

PHONE_PATTERN = r"^\+[1-9]\d{7,14}$"


class ProfileUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    full_name: str = Field(min_length=2, max_length=255)
    age: int = Field(ge=18, le=65, description="Age must be between 18 and 65")
    phone_whatsapp: str = Field(
        pattern=PHONE_PATTERN,
        description="WhatsApp number in E.164 format, e.g. +919876543210",
    )
    blood_group: BloodGroup
    city: str = Field(min_length=2, max_length=120)
    last_donation_date: date | None = None

    @field_validator("last_donation_date")
    @classmethod
    def _not_in_future(cls, value: date | None) -> date | None:
        if value is not None and value > date.today():
            raise ValueError("last_donation_date cannot be in the future")
        return value


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: EmailStr
    full_name: str | None = None
    phone_whatsapp: str | None = None
    age: int | None = None
    blood_group: BloodGroup | None = None
    city: str | None = None
    last_donation_date: date | None = None
    eligibility_status: EligibilityStatus
    next_eligible_date: date | None = None
    is_google_verified: bool
    is_aadhaar_verified: bool
    created_at: datetime
    updated_at: datetime


class EligibilityInfo(BaseModel):
    status: EligibilityStatus
    is_eligible: bool
    next_eligible_date: date | None = None
    days_until_eligible: int = 0


class ActiveMatchAlert(BaseModel):
    notification_id: uuid.UUID
    request_id: uuid.UUID
    patient_name: str
    blood_group: BloodGroup
    hospital_name: str
    city: str
    urgency: Urgency
    notified_at: datetime


class DonorMeResponse(BaseModel):
    profile: UserRead
    eligibility: EligibilityInfo
    active_alerts: list[ActiveMatchAlert] = Field(default_factory=list)
