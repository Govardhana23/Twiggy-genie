from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.app.db.database import get_db
from backend.app.models.user import User
from backend.app.schemas.commerce import (
    AddToCartRequest,
    CartOut,
    MenuResponse,
    OrderOut,
    OrderPreviewOut,
    PlaceOrderRequest,
    RestaurantOut,
    UpdateCartItemRequest,
)
from backend.app.security.auth import get_current_user
from backend.app.services import commerce as commerce_svc
from backend.app.services.commerce import CommerceError

router = APIRouter(prefix="/api", tags=["commerce"])


def _raise_http(exc: CommerceError):
    raise HTTPException(
        status_code=exc.status_code,
        detail={"code": exc.code, "message": exc.message},
    )


@router.get("/restaurants", response_model=list[RestaurantOut])
def list_restaurants(
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    q: Optional[str] = None,
    min_rating: Optional[float] = Query(default=None, ge=0, le=5),
    max_price_band: Optional[int] = Query(default=None, ge=1, le=4),
    only_open: bool = True,
    max_eta_minutes: Optional[int] = Query(default=None, ge=1),
    limit: int = Query(default=20, ge=1, le=120),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return commerce_svc.search_restaurants(
        db=db,
        user=current_user,
        city=city,
        cuisine=cuisine,
        query=q,
        min_rating=min_rating,
        max_price_band=max_price_band,
        only_open=only_open,
        max_eta_minutes=max_eta_minutes,
        limit=limit,
    )


@router.get("/restaurants/{restaurant_id}/menu", response_model=MenuResponse)
def get_restaurant_menu(
    restaurant_id: str,
    safe_only: bool = True,
    q: Optional[str] = None,
    max_price: Optional[int] = Query(default=None, ge=1),
    min_spice: Optional[int] = Query(default=None, ge=0, le=5),
    max_spice: Optional[int] = Query(default=None, ge=0, le=5),
    jain_only: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return commerce_svc.get_menu(
            db=db,
            user=current_user,
            restaurant_id=restaurant_id,
            apply_user_safety_filters=safe_only,
            query=q,
            max_price=max_price,
            min_spice=min_spice,
            max_spice=max_spice,
            jain_only=jain_only,
        )
    except CommerceError as exc:
        _raise_http(exc)


@router.get("/cart", response_model=CartOut)
def get_cart(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return commerce_svc.view_cart(db, current_user)


@router.post("/cart/items", response_model=CartOut)
def add_cart_item(
    payload: AddToCartRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return commerce_svc.add_to_cart(
            db=db,
            user=current_user,
            dish_id=payload.dish_id,
            quantity=payload.quantity,
            replace_cart=payload.replace_cart,
        )
    except CommerceError as exc:
        _raise_http(exc)


@router.patch("/cart/items/{dish_id}", response_model=CartOut)
def update_cart_item(
    dish_id: str,
    payload: UpdateCartItemRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return commerce_svc.update_cart_item(db, current_user, dish_id, payload.quantity)
    except CommerceError as exc:
        _raise_http(exc)


@router.delete("/cart", response_model=CartOut)
def clear_user_cart(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return commerce_svc.clear_cart(db, current_user)


@router.post("/orders/preview", response_model=OrderPreviewOut)
def preview_user_order(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return commerce_svc.preview_order(db, current_user)
    except CommerceError as exc:
        _raise_http(exc)


@router.post("/orders", response_model=OrderOut)
def place_user_order(
    payload: PlaceOrderRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return commerce_svc.place_order(
            db=db,
            user=current_user,
            confirmation_id=payload.confirmation_id,
            high_value_confirmed=payload.high_value_confirmed,
        )
    except CommerceError as exc:
        _raise_http(exc)


@router.get("/orders", response_model=list[OrderOut])
def get_user_orders(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return commerce_svc.list_orders(db, current_user)


@router.get("/orders/{order_id}", response_model=OrderOut)
def get_order_status(
    order_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return commerce_svc.track_order(db, current_user, order_id)
    except CommerceError as exc:
        _raise_http(exc)


@router.post("/orders/{order_id}/cancel", response_model=OrderOut)
def cancel_user_order(
    order_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return commerce_svc.cancel_order(db, current_user, order_id)
    except CommerceError as exc:
        _raise_http(exc)
