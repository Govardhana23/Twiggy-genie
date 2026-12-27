import uuid
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.db.database import get_db
from backend.app.models.user import User
from backend.app.schemas.auth import (
    AuthTokenResponse,
    TestTokenRequest,
    UserLoginRequest,
    UserProfileResponse,
    UserProfileUpdateRequest,
    UserRegisterRequest,
)
from backend.app.security.auth import (
    CITY_CENTERS,
    create_access_token,
    get_current_user,
    hash_password,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _to_profile(user: User) -> UserProfileResponse:
    return UserProfileResponse(
        id=user.id,
        email=user.email,
        name=user.name,
        diet=user.diet,
        allergens=user.allergens,
        city=user.city,
        address=user.address,
        lat=user.lat,
        lng=user.lng,
        budget=user.budget,
    )


def _resolve_coords(city: str, lat: float | None, lng: float | None) -> tuple[float, float]:
    if lat is not None and lng is not None:
        return lat, lng
    return CITY_CENTERS.get(city, CITY_CENTERS["Bengaluru"])


@router.post("/register", response_model=AuthTokenResponse, status_code=status.HTTP_201_CREATED)
def register(payload: UserRegisterRequest, db: Session = Depends(get_db)):
    existing = db.query(User).filter(User.email == payload.email.lower()).first()
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")

    lat, lng = _resolve_coords(payload.city, payload.lat, payload.lng)
    user = User(
        id=f"usr_{uuid.uuid4().hex[:12]}",
        email=payload.email.lower(),
        name=payload.name,
        password_hash=hash_password(payload.password),
        diet=payload.diet,
        city=payload.city,
        address=payload.address,
        lat=lat,
        lng=lng,
        budget=payload.budget,
    )
    user.allergens = payload.allergens
    db.add(user)
    db.commit()
    db.refresh(user)

    token = create_access_token(user.id)
    return AuthTokenResponse(access_token=token, user=_to_profile(user))


@router.post("/login", response_model=AuthTokenResponse)
def login(payload: UserLoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == payload.email.lower()).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")

    token = create_access_token(user.id)
    return AuthTokenResponse(access_token=token, user=_to_profile(user))


@router.get("/me", response_model=UserProfileResponse)
def get_me(current_user: User = Depends(get_current_user)):
    return _to_profile(current_user)


@router.put("/profile", response_model=UserProfileResponse)
def update_profile(
    payload: UserProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if payload.name is not None:
        current_user.name = payload.name
    if payload.diet is not None:
        current_user.diet = payload.diet
    if payload.allergens is not None:
        current_user.allergens = payload.allergens
    if payload.city is not None:
        current_user.city = payload.city
        if payload.lat is None and payload.lng is None:
            current_user.lat, current_user.lng = _resolve_coords(payload.city, None, None)
    if payload.address is not None:
        current_user.address = payload.address
    if payload.lat is not None:
        current_user.lat = payload.lat
    if payload.lng is not None:
        current_user.lng = payload.lng
    if payload.budget is not None:
        current_user.budget = payload.budget

    db.commit()
    db.refresh(current_user)
    return _to_profile(current_user)


@router.post("/test-token", response_model=AuthTokenResponse)
def issue_test_token(payload: TestTokenRequest, db: Session = Depends(get_db)):
    if not settings.allow_test_token:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Test token endpoint disabled")

    email = payload.email.lower()
    user = db.query(User).filter(User.email == email).first()
    lat, lng = _resolve_coords(payload.city, payload.lat, payload.lng)

    if not user:
        user = User(
            id=f"usr_{uuid.uuid4().hex[:12]}",
            email=email,
            name=payload.name,
            password_hash=hash_password("TestToken!123"),
            diet=payload.diet,
            city=payload.city,
            address=payload.address,
            lat=lat,
            lng=lng,
            budget=payload.budget,
        )
        user.allergens = payload.allergens
        db.add(user)
    else:
        user.name = payload.name
        user.diet = payload.diet
        user.allergens = payload.allergens
        user.city = payload.city
        user.address = payload.address
        user.lat = lat
        user.lng = lng
        user.budget = payload.budget

    db.commit()
    db.refresh(user)
    token = create_access_token(user.id)
    return AuthTokenResponse(access_token=token, user=_to_profile(user))
