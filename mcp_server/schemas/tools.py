from typing import Optional
from pydantic import BaseModel, Field


class SearchRestaurantsInput(BaseModel):
    city: Optional[str] = Field(default=None, description="City name (defaults to user's profile city)")
    cuisine: Optional[str] = Field(default=None, description="Cuisine filter, e.g. South Indian, Chinese, Biryani")
    query: Optional[str] = Field(default=None, description="Restaurant name or keyword")
    min_rating: Optional[float] = Field(default=None, ge=0, le=5)
    max_price_band: Optional[int] = Field(default=None, ge=1, le=4)
    only_open: bool = Field(default=True, description="Only return currently open restaurants")
    max_eta_minutes: Optional[int] = Field(default=None, ge=1, description="Maximum estimated delivery minutes")
    limit: int = Field(default=15, ge=1, le=50)


class GetMenuInput(BaseModel):
    restaurant_id: str = Field(description="Restaurant ID, e.g. R001")
    query: Optional[str] = Field(default=None, description="Filter dish name")
    max_price: Optional[int] = Field(default=None, ge=1, description="Maximum dish price in INR")
    min_spice: Optional[int] = Field(default=None, ge=0, le=5)
    max_spice: Optional[int] = Field(default=None, ge=0, le=5)
    jain_only: bool = Field(default=False)
    safe_only: bool = Field(default=True, description="Filter out dishes incompatible with user diet/allergens")


class AddToCartInput(BaseModel):
    dish_id: str = Field(description="Database dish ID, e.g. D0001")
    quantity: int = Field(default=1, ge=1, le=50)
    replace_cart: bool = Field(default=False, description="Replace existing cart if from another restaurant")


class ViewCartInput(BaseModel):
    pass


class PreviewOrderInput(BaseModel):
    pass


class PlaceOrderInput(BaseModel):
    confirmation_id: str = Field(description="Single-use confirmation ID from preview_order")
    high_value_confirmed: bool = Field(
        default=False,
        description="Must be true when order total exceeds ₹2,000 and user explicitly confirmed",
    )


class TrackOrderInput(BaseModel):
    order_id: str = Field(description="Order ID, e.g. ORD-1234ABCD")


class CancelOrderInput(BaseModel):
    order_id: str = Field(description="Order ID to cancel")
    reason: str = Field(default="Cancelled by user")
