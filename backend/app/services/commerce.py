"""Core commerce service shared by REST API, MCP server, and Genie agent."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import update
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.models.catalog import Dish, Restaurant
from backend.app.models.commerce import (
    Cart,
    CartItem,
    Order,
    OrderConfirmation,
    OrderEvent,
    OrderItem,
)
from backend.app.models.user import User
from backend.app.schemas.commerce import (
    CartItemOut,
    CartOut,
    DishOut,
    MenuResponse,
    OrderEventOut,
    OrderItemOut,
    OrderOut,
    OrderPreviewOut,
    RestaurantOut,
)
from backend.app.security.safety import (
    SafetyViolationError,
    find_allergen_conflicts,
    haversine_km,
    is_dish_diet_compatible,
    sanitize_untrusted_text,
    validate_dish_for_user,
)


class CommerceError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _calc_distance_and_eta(user: User, restaurant: Restaurant, max_prep_minutes: int = 15) -> tuple[float, int, int]:
    dist_km = round(haversine_km(user.lat, user.lng, restaurant.lat, restaurant.lng), 2)
    travel_minutes = max(5, round(dist_km * 3.0))
    eta_minutes = int(max_prep_minutes) + travel_minutes
    delivery_fee_inr = 25 + min(60, round(dist_km * 4))
    return dist_km, eta_minutes, delivery_fee_inr


def _to_restaurant_out(user: User, restaurant: Restaurant, sanitize_desc: bool = True) -> RestaurantOut:
    dist_km, eta_minutes, _ = _calc_distance_and_eta(user, restaurant, max_prep_minutes=15)
    desc = sanitize_untrusted_text(restaurant.description) if sanitize_desc else restaurant.description
    return RestaurantOut(
        id=restaurant.id,
        name=restaurant.name,
        city=restaurant.city,
        cuisine=restaurant.cuisine,
        description=desc,
        lat=restaurant.lat,
        lng=restaurant.lng,
        rating=restaurant.rating,
        open_hours=restaurant.open_hours,
        is_open=restaurant.is_open,
        price_band=restaurant.price_band,
        distance_km=dist_km,
        estimated_delivery_minutes=eta_minutes,
    )


def _to_dish_out(dish: Dish) -> DishOut:
    return DishOut(
        id=dish.id,
        restaurant_id=dish.restaurant_id,
        name=dish.name,
        veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        spice_level=dish.spice_level,
        allergens=dish.allergens,
        price=dish.price,
        prep_minutes=dish.prep_minutes,
        rating=dish.rating,
    )


def search_restaurants(
    db: Session,
    user: User,
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    query: Optional[str] = None,
    min_rating: Optional[float] = None,
    max_price_band: Optional[int] = None,
    only_open: bool = True,
    max_eta_minutes: Optional[int] = None,
    limit: int = 20,
) -> list[RestaurantOut]:
    q = db.query(Restaurant)
    target_city = city or user.city
    if target_city:
        q = q.filter(Restaurant.city.ilike(target_city.strip()))
    if cuisine:
        q = q.filter(Restaurant.cuisine.ilike(f"%{cuisine.strip()}%"))
    if min_rating is not None:
        q = q.filter(Restaurant.rating >= min_rating)
    if max_price_band is not None:
        q = q.filter(Restaurant.price_band <= max_price_band)
    if only_open:
        q = q.filter(Restaurant.is_open.is_(True))
    if query:
        term = f"%{query.strip()}%"
        q = q.filter(
            (Restaurant.name.ilike(term))
            | (Restaurant.cuisine.ilike(term))
            | (Restaurant.id.ilike(term))
        )

    rows = q.order_by(Restaurant.rating.desc(), Restaurant.id.asc()).all()
    results: list[RestaurantOut] = []
    for r in rows:
        out = _to_restaurant_out(user, r, sanitize_desc=True)
        if max_eta_minutes is not None and (out.estimated_delivery_minutes or 999) > max_eta_minutes:
            continue
        results.append(out)
        if len(results) >= limit:
            break
    return results


def get_menu(
    db: Session,
    user: User,
    restaurant_id: str,
    apply_user_safety_filters: bool = True,
    query: Optional[str] = None,
    max_price: Optional[int] = None,
    min_spice: Optional[int] = None,
    max_spice: Optional[int] = None,
    jain_only: bool = False,
) -> MenuResponse:
    restaurant = db.query(Restaurant).filter(Restaurant.id == restaurant_id.strip().upper()).first()
    if not restaurant:
        raise CommerceError("RESTAURANT_NOT_FOUND", f"Restaurant '{restaurant_id}' not found", 404)

    dishes_q = db.query(Dish).filter(Dish.restaurant_id == restaurant.id)
    if query:
        dishes_q = dishes_q.filter(Dish.name.ilike(f"%{query.strip()}%"))
    if max_price is not None:
        dishes_q = dishes_q.filter(Dish.price <= max_price)
    if min_spice is not None:
        dishes_q = dishes_q.filter(Dish.spice_level >= min_spice)
    if max_spice is not None:
        dishes_q = dishes_q.filter(Dish.spice_level <= max_spice)
    if jain_only:
        dishes_q = dishes_q.filter(Dish.jain_friendly.is_(True))

    all_dishes = dishes_q.order_by(Dish.rating.desc(), Dish.id.asc()).all()
    filtered_out = 0
    visible_dishes: list[DishOut] = []

    for d in all_dishes:
        if apply_user_safety_filters:
            if not is_dish_diet_compatible(user.diet, d) or find_allergen_conflicts(user.allergens, d):
                filtered_out += 1
                continue
        visible_dishes.append(_to_dish_out(d))

    return MenuResponse(
        restaurant=_to_restaurant_out(user, restaurant, sanitize_desc=True),
        dishes=visible_dishes,
        filtered_out_count=filtered_out,
    )


def _get_or_create_cart(db: Session, user: User) -> Cart:
    cart = db.query(Cart).filter(Cart.user_id == user.id).first()
    if not cart:
        cart = Cart(id=f"cart_{uuid.uuid4().hex[:12]}", user_id=user.id, restaurant_id=None)
        db.add(cart)
        db.flush()
    return cart


def _build_cart_out(user: User, cart: Cart) -> CartOut:
    if not cart.items:
        return CartOut()

    restaurant = cart.restaurant
    items_out: list[CartItemOut] = []
    subtotal = 0
    max_prep = 10

    for ci in cart.items:
        dish = ci.dish
        line_total = dish.price * ci.quantity
        subtotal += line_total
        max_prep = max(max_prep, dish.prep_minutes)
        items_out.append(
            CartItemOut(
                dish_id=dish.id,
                dish_name=dish.name,
                unit_price_inr=dish.price,
                quantity=ci.quantity,
                line_total_inr=line_total,
                veg_type=dish.veg_type,
                jain_friendly=dish.jain_friendly,
                allergens=dish.allergens,
            )
        )

    if restaurant:
        _, eta_minutes, delivery_fee = _calc_distance_and_eta(user, restaurant, max_prep_minutes=max_prep)
    else:
        eta_minutes, delivery_fee = max_prep + 10, 30

    return CartOut(
        restaurant_id=restaurant.id if restaurant else None,
        restaurant_name=restaurant.name if restaurant else None,
        items=items_out,
        subtotal_inr=subtotal,
        delivery_fee_inr=delivery_fee,
        total_inr=subtotal + delivery_fee,
        eta_minutes=eta_minutes,
    )


def view_cart(db: Session, user: User) -> CartOut:
    cart = db.query(Cart).filter(Cart.user_id == user.id).first()
    if not cart:
        return CartOut()
    return _build_cart_out(user, cart)


def add_to_cart(
    db: Session,
    user: User,
    dish_id: str,
    quantity: int = 1,
    replace_cart: bool = False,
) -> CartOut:
    if quantity < 1 or quantity > 50:
        raise CommerceError("INVALID_QUANTITY", "Quantity must be between 1 and 50", 400)

    dish = db.query(Dish).filter(Dish.id == dish_id.strip().upper()).first()
    if not dish:
        raise CommerceError("DISH_NOT_FOUND", f"Dish '{dish_id}' does not exist in catalog", 404)

    restaurant = dish.restaurant
    try:
        validate_dish_for_user(user, dish, restaurant)
    except SafetyViolationError as exc:
        raise CommerceError(exc.code, exc.message, 400) from exc

    cart = _get_or_create_cart(db, user)
    if cart.restaurant_id and cart.restaurant_id != dish.restaurant_id and cart.items:
        if not replace_cart:
            raise CommerceError(
                "DIFFERENT_RESTAURANT",
                f"Your cart has items from {cart.restaurant.name} ({cart.restaurant_id}). "
                f"Clear cart or pass replace_cart=True to order from {restaurant.name}.",
                409,
            )
        db.query(CartItem).filter(CartItem.cart_id == cart.id).delete()
        cart.items.clear()

    cart.restaurant_id = dish.restaurant_id
    cart.updated_at = _utc_now()

    existing_item = next((i for i in cart.items if i.dish_id == dish.id), None)
    if existing_item:
        existing_item.quantity = min(50, existing_item.quantity + quantity)
    else:
        item = CartItem(cart_id=cart.id, dish_id=dish.id, quantity=quantity)
        db.add(item)

    db.commit()
    db.refresh(cart)
    return _build_cart_out(user, cart)


def update_cart_item(db: Session, user: User, dish_id: str, quantity: int) -> CartOut:
    cart = db.query(Cart).filter(Cart.user_id == user.id).first()
    if not cart or not cart.items:
        raise CommerceError("EMPTY_CART", "Your cart is empty", 400)

    target_id = dish_id.strip().upper()
    existing_item = next((i for i in cart.items if i.dish_id == target_id), None)
    if not existing_item:
        raise CommerceError("ITEM_NOT_IN_CART", f"Dish '{dish_id}' is not in your cart", 404)

    if quantity <= 0:
        db.delete(existing_item)
        db.flush()
        remaining = db.query(CartItem).filter(CartItem.cart_id == cart.id).count()
        if remaining == 0:
            cart.restaurant_id = None
    else:
        existing_item.quantity = min(50, quantity)

    cart.updated_at = _utc_now()
    db.commit()
    db.refresh(cart)
    return _build_cart_out(user, cart)


def clear_cart(db: Session, user: User) -> CartOut:
    cart = db.query(Cart).filter(Cart.user_id == user.id).first()
    if cart:
        db.query(CartItem).filter(CartItem.cart_id == cart.id).delete()
        cart.restaurant_id = None
        cart.updated_at = _utc_now()
        db.commit()
    return CartOut()


def preview_order(db: Session, user: User) -> OrderPreviewOut:
    cart = db.query(Cart).filter(Cart.user_id == user.id).first()
    if not cart or not cart.items or not cart.restaurant:
        raise CommerceError("EMPTY_CART", "Cannot preview order: your cart is empty", 400)

    restaurant = cart.restaurant
    if not restaurant.is_open:
        raise CommerceError(
            "RESTAURANT_CLOSED",
            f"Restaurant '{restaurant.name}' ({restaurant.id}) is currently closed.",
            400,
        )

    for ci in cart.items:
        try:
            validate_dish_for_user(user, ci.dish, restaurant)
        except SafetyViolationError as exc:
            raise CommerceError(exc.code, exc.message, 400) from exc

    cart_out = _build_cart_out(user, cart)
    now = _utc_now()
    expires_at = now + timedelta(seconds=settings.confirmation_ttl_seconds)
    requires_high_value = cart_out.total_inr > settings.high_value_threshold_inr

    snapshot = [
        {
            "dish_id": item.dish_id,
            "dish_name": item.dish_name,
            "unit_price_inr": item.unit_price_inr,
            "quantity": item.quantity,
            "line_total_inr": item.line_total_inr,
        }
        for item in cart_out.items
    ]

    conf = OrderConfirmation(
        id=f"conf_{uuid.uuid4().hex[:16]}",
        user_id=user.id,
        restaurant_id=restaurant.id,
        cart_snapshot_json=json.dumps(snapshot),
        subtotal_inr=cart_out.subtotal_inr,
        delivery_fee_inr=cart_out.delivery_fee_inr,
        total_inr=cart_out.total_inr,
        eta_minutes=cart_out.eta_minutes,
        requires_high_value_confirm=requires_high_value,
        high_value_confirmed=False,
        expires_at=expires_at,
        used_at=None,
        created_at=now,
    )
    db.add(conf)
    db.commit()

    return OrderPreviewOut(
        confirmation_id=conf.id,
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
        items=cart_out.items,
        subtotal_inr=cart_out.subtotal_inr,
        delivery_fee_inr=cart_out.delivery_fee_inr,
        total_inr=cart_out.total_inr,
        eta_minutes=cart_out.eta_minutes,
        delivery_address=f"{user.address}, {user.city}",
        requires_high_value_confirm=requires_high_value,
        high_value_threshold_inr=settings.high_value_threshold_inr,
        expires_at=expires_at.isoformat(),
    )


def place_order(
    db: Session,
    user: User,
    confirmation_id: str,
    high_value_confirmed: bool = False,
) -> OrderOut:
    now = _utc_now()
    conf = (
        db.query(OrderConfirmation)
        .filter(OrderConfirmation.id == confirmation_id.strip())
        .first()
    )
    if not conf or conf.user_id != user.id:
        raise CommerceError("INVALID_CONFIRMATION", "Confirmation ID not found for this user", 404)

    if conf.used_at is not None:
        raise CommerceError("CONFIRMATION_ALREADY_USED", "Confirmation ID has already been used", 409)

    if _ensure_utc(conf.expires_at) <= now:
        raise CommerceError("CONFIRMATION_EXPIRED", "Confirmation ID has expired. Please preview your order again.", 410)

    if conf.requires_high_value_confirm and not high_value_confirmed:
        raise CommerceError(
            "HIGH_VALUE_CONFIRMATION_REQUIRED",
            f"Order total ₹{conf.total_inr} exceeds ₹{settings.high_value_threshold_inr}. "
            "Explicit high_value_confirmed=True is required.",
            400,
        )

    restaurant = db.query(Restaurant).filter(Restaurant.id == conf.restaurant_id).first()
    if not restaurant or not restaurant.is_open:
        raise CommerceError("RESTAURANT_CLOSED", "Restaurant is currently closed", 400)

    snapshot = conf.cart_snapshot
    if not snapshot:
        raise CommerceError("EMPTY_CART", "Confirmation snapshot has no items", 400)

    # Re-validate every dish against DB & user safety constraints before claiming confirmation
    db_dishes: dict[str, Dish] = {}
    for entry in snapshot:
        dish = db.query(Dish).filter(Dish.id == entry["dish_id"]).first()
        if not dish:
            raise CommerceError("DISH_NOT_FOUND", f"Dish {entry['dish_id']} no longer exists", 400)
        try:
            validate_dish_for_user(user, dish, restaurant)
        except SafetyViolationError as exc:
            raise CommerceError(exc.code, exc.message, 400) from exc
        db_dishes[dish.id] = dish

    # Atomic single-use claim to prevent concurrent replay
    claim_stmt = (
        update(OrderConfirmation)
        .where(
            OrderConfirmation.id == conf.id,
            OrderConfirmation.user_id == user.id,
            OrderConfirmation.used_at.is_(None),
            OrderConfirmation.expires_at > now,
        )
        .values(used_at=now, high_value_confirmed=bool(high_value_confirmed))
    )
    res = db.execute(claim_stmt, execution_options={"synchronize_session": False})
    if res.rowcount != 1:
        db.rollback()
        raise CommerceError("CONFIRMATION_ALREADY_USED", "Confirmation ID could not be claimed (already used or expired)", 409)
    db.expire(conf)

    order = Order(
        id=f"ORD-{uuid.uuid4().hex[:8].upper()}",
        user_id=user.id,
        restaurant_id=restaurant.id,
        confirmation_id=conf.id,
        status="placed",
        subtotal_inr=conf.subtotal_inr,
        delivery_fee_inr=conf.delivery_fee_inr,
        total_inr=conf.total_inr,
        eta_minutes=conf.eta_minutes,
        delivery_address=f"{user.address}, {user.city}",
        created_at=now,
        updated_at=now,
    )
    db.add(order)
    db.flush()

    for entry in snapshot:
        dish = db_dishes[entry["dish_id"]]
        db.add(
            OrderItem(
                order_id=order.id,
                dish_id=dish.id,
                dish_name=dish.name,
                unit_price_inr=dish.price,
                quantity=int(entry["quantity"]),
            )
        )

    db.add(
        OrderEvent(
            order_id=order.id,
            status="placed",
            message=f"Order placed with {restaurant.name}. Waiting for restaurant confirmation.",
            created_at=now,
        )
    )

    # Clear user's cart
    cart = db.query(Cart).filter(Cart.user_id == user.id).first()
    if cart:
        db.query(CartItem).filter(CartItem.cart_id == cart.id).delete()
        cart.restaurant_id = None
        cart.updated_at = now

    db.commit()
    db.refresh(order)
    return _to_order_out(order)


def _to_order_out(order: Order) -> OrderOut:
    return OrderOut(
        order_id=order.id,
        restaurant_id=order.restaurant_id,
        restaurant_name=order.restaurant.name if order.restaurant else order.restaurant_id,
        status=order.status,
        subtotal_inr=order.subtotal_inr,
        delivery_fee_inr=order.delivery_fee_inr,
        total_inr=order.total_inr,
        eta_minutes=order.eta_minutes,
        delivery_address=order.delivery_address,
        items=[
            OrderItemOut(
                dish_id=i.dish_id,
                dish_name=i.dish_name,
                unit_price_inr=i.unit_price_inr,
                quantity=i.quantity,
                line_total_inr=i.unit_price_inr * i.quantity,
            )
            for i in order.items
        ],
        events=[
            OrderEventOut(
                status=e.status,
                message=e.message,
                created_at=_ensure_utc(e.created_at).isoformat(),
            )
            for e in order.events
        ],
        created_at=_ensure_utc(order.created_at).isoformat(),
        updated_at=_ensure_utc(order.updated_at).isoformat(),
    )


def track_order(db: Session, user: User, order_id: str) -> OrderOut:
    order = (
        db.query(Order)
        .filter(Order.id == order_id.strip().upper(), Order.user_id == user.id)
        .first()
    )
    if not order:
        raise CommerceError("ORDER_NOT_FOUND", f"Order '{order_id}' not found", 404)
    return _to_order_out(order)


def list_orders(db: Session, user: User) -> list[OrderOut]:
    orders = (
        db.query(Order)
        .filter(Order.user_id == user.id)
        .order_by(Order.created_at.desc())
        .all()
    )
    return [_to_order_out(o) for o in orders]


def cancel_order(db: Session, user: User, order_id: str, reason: str = "Cancelled by user") -> OrderOut:
    order = (
        db.query(Order)
        .filter(Order.id == order_id.strip().upper(), Order.user_id == user.id)
        .first()
    )
    if not order:
        raise CommerceError("ORDER_NOT_FOUND", f"Order '{order_id}' not found", 404)

    if order.status not in {"placed", "confirmed"}:
        raise CommerceError(
            "ORDER_NOT_CANCELLABLE",
            f"Order '{order.id}' cannot be cancelled in status '{order.status}'.",
            409,
        )

    now = _utc_now()
    order.status = "cancelled"
    order.updated_at = now
    db.add(
        OrderEvent(
            order_id=order.id,
            status="cancelled",
            message=reason,
            created_at=now,
        )
    )
    db.commit()
    db.refresh(order)
    return _to_order_out(order)
