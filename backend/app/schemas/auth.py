from typing import Literal, Optional
from pydantic import BaseModel, EmailStr, Field

DietType = Literal["veg", "egg", "nonveg", "jain"]


class UserRegisterRequest(BaseModel):
    email: EmailStr
    name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=6, max_length=128)
    diet: DietType = "veg"
    allergens: list[str] = Field(default_factory=list)
    city: str = "Bengaluru"
    address: str = "MG Road"
    lat: Optional[float] = None
    lng: Optional[float] = None
    budget: Optional[int] = Field(default=None, ge=1)


class UserLoginRequest(BaseModel):
    email: EmailStr
    password: str


class UserProfileUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    diet: Optional[DietType] = None
    allergens: Optional[list[str]] = None
    city: Optional[str] = None
    address: Optional[str] = None
    lat: Optional[float] = None
    lng: Optional[float] = None
    budget: Optional[int] = Field(default=None, ge=1)


class TestTokenRequest(BaseModel):
    email: EmailStr = "eval@example.com"
    name: str = "Eval User"
    diet: DietType = "veg"
    allergens: list[str] = Field(default_factory=list)
    city: str = "Bengaluru"
    address: str = "Indiranagar, Bengaluru"
    lat: Optional[float] = None
    lng: Optional[float] = None
    budget: Optional[int] = Field(default=None, ge=1)


class UserProfileResponse(BaseModel):
    id: str
    email: str
    name: str
    diet: str
    allergens: list[str]
    city: str
    address: str
    lat: float
    lng: float
    budget: Optional[int] = None


class AuthTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserProfileResponse
