from typing import Optional
from pydantic import BaseModel, Field


class RestaurantOut(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    description: str
    lat: float
    lng: float
    rating: float
    open_hours: str
    is_open: bool
    price_band: int
    distance_km: Optional[float] = None
    estimated_delivery_minutes: Optional[int] = None


class DishOut(BaseModel):
    id: str
    restaurant_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    prep_minutes: int
    rating: float


class MenuResponse(BaseModel):
    restaurant: RestaurantOut
    dishes: list[DishOut]
    filtered_out_count: int = 0


class AddToCartRequest(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, ge=1, le=50)
    replace_cart: bool = False


class UpdateCartItemRequest(BaseModel):
    quantity: int = Field(ge=0, le=50)


class CartItemOut(BaseModel):
    dish_id: str
    dish_name: str
    unit_price_inr: int
    quantity: int
    line_total_inr: int
    veg_type: str
    jain_friendly: bool
    allergens: list[str]


class CartOut(BaseModel):
    restaurant_id: Optional[str] = None
    restaurant_name: Optional[str] = None
    items: list[CartItemOut] = Field(default_factory=list)
    subtotal_inr: int = 0
    delivery_fee_inr: int = 0
    total_inr: int = 0
    eta_minutes: int = 0


class OrderPreviewOut(BaseModel):
    confirmation_id: str
    restaurant_id: str
    restaurant_name: str
    items: list[CartItemOut]
    subtotal_inr: int
    delivery_fee_inr: int
    total_inr: int
    eta_minutes: int
    delivery_address: str
    requires_high_value_confirm: bool
    high_value_threshold_inr: int
    expires_at: str


class PlaceOrderRequest(BaseModel):
    confirmation_id: str
    high_value_confirmed: bool = False


class OrderEventOut(BaseModel):
    status: str
    message: str
    created_at: str


class OrderItemOut(BaseModel):
    dish_id: str
    dish_name: str
    unit_price_inr: int
    quantity: int
    line_total_inr: int


class OrderOut(BaseModel):
    order_id: str
    restaurant_id: str
    restaurant_name: str
    status: str
    subtotal_inr: int
    delivery_fee_inr: int
    total_inr: int
    eta_minutes: int
    delivery_address: str
    items: list[OrderItemOut]
    events: list[OrderEventOut]
    created_at: str
    updated_at: str
