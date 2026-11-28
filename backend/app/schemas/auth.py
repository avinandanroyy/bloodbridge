from pydantic import BaseModel, Field

from app.schemas.user import UserRead

AADHAAR_PATTERN = r"^\d{12}$"
OTP_PATTERN = r"^\d{6}$"


class GoogleAuthRequest(BaseModel):
    id_token: str = Field(min_length=1)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserRead


class EkycInitiateRequest(BaseModel):
    aadhaar_number: str = Field(pattern=AADHAAR_PATTERN)


class EkycInitiateResponse(BaseModel):
    reference_id: str
    message: str


class EkycVerifyRequest(BaseModel):
    reference_id: str = Field(min_length=3, max_length=255)
    otp: str = Field(pattern=OTP_PATTERN)


class EkycVerifyResponse(BaseModel):
    verified: bool
    reference_id: str
    message: str
