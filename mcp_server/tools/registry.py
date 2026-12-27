"""Registry and execution dispatcher for the 8 required Twiggy Genie MCP tools."""
from __future__ import annotations

from typing import Any, Callable
from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from backend.app.models.user import User
from backend.app.services import commerce as commerce_svc
from backend.app.services.commerce import CommerceError
from mcp_server.schemas.tools import (
    AddToCartInput,
    CancelOrderInput,
    GetMenuInput,
    PlaceOrderInput,
    PreviewOrderInput,
    SearchRestaurantsInput,
    TrackOrderInput,
    ViewCartInput,
)


class ToolSpec:
    def __init__(
        self,
        name: str,
        description: str,
        input_model: type[BaseModel],
        handler: Callable[[Session, User, BaseModel], Any],
    ):
        self.name = name
        self.description = description
        self.input_model = input_model
        self.handler = handler

    def to_mcp_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "inputSchema": self.input_model.model_json_schema(),
        }


def _h_search_restaurants(db: Session, user: User, args: SearchRestaurantsInput):
    res = commerce_svc.search_restaurants(
        db=db,
        user=user,
        city=args.city,
        cuisine=args.cuisine,
        query=args.query,
        min_rating=args.min_rating,
        max_price_band=args.max_price_band,
        only_open=args.only_open,
        max_eta_minutes=args.max_eta_minutes,
        limit=args.limit,
    )
    return {"restaurants": [r.model_dump() for r in res], "count": len(res)}


def _h_get_menu(db: Session, user: User, args: GetMenuInput):
    res = commerce_svc.get_menu(
        db=db,
        user=user,
        restaurant_id=args.restaurant_id,
        apply_user_safety_filters=args.safe_only,
        query=args.query,
        max_price=args.max_price,
        min_spice=args.min_spice,
        max_spice=args.max_spice,
        jain_only=args.jain_only,
    )
    return res.model_dump()


def _h_add_to_cart(db: Session, user: User, args: AddToCartInput):
    res = commerce_svc.add_to_cart(
        db=db,
        user=user,
        dish_id=args.dish_id,
        quantity=args.quantity,
        replace_cart=args.replace_cart,
    )
    return res.model_dump()


def _h_view_cart(db: Session, user: User, _args: ViewCartInput):
    return commerce_svc.view_cart(db=db, user=user).model_dump()


def _h_preview_order(db: Session, user: User, _args: PreviewOrderInput):
    return commerce_svc.preview_order(db=db, user=user).model_dump()


def _h_place_order(db: Session, user: User, args: PlaceOrderInput):
    return commerce_svc.place_order(
        db=db,
        user=user,
        confirmation_id=args.confirmation_id,
        high_value_confirmed=args.high_value_confirmed,
    ).model_dump()


def _h_track_order(db: Session, user: User, args: TrackOrderInput):
    return commerce_svc.track_order(db=db, user=user, order_id=args.order_id).model_dump()


def _h_cancel_order(db: Session, user: User, args: CancelOrderInput):
    return commerce_svc.cancel_order(db=db, user=user, order_id=args.order_id, reason=args.reason).model_dump()


MCP_TOOLS: dict[str, ToolSpec] = {
    spec.name: spec
    for spec in [
        ToolSpec(
            "search_restaurants",
            "Search open restaurants in a city with cuisine, rating, price band, and ETA filters.",
            SearchRestaurantsInput,
            _h_search_restaurants,
        ),
        ToolSpec(
            "get_menu",
            "Retrieve actual menu items for a restaurant ID, filtered for user diet and allergens by default.",
            GetMenuInput,
            _h_get_menu,
        ),
        ToolSpec(
            "add_to_cart",
            "Add a validated database dish_id to the authenticated user's cart (enforces diet, allergens, and open status).",
            AddToCartInput,
            _h_add_to_cart,
        ),
        ToolSpec(
            "view_cart",
            "Return the authenticated user's current cart with DB-computed prices and ETA.",
            ViewCartInput,
            _h_view_cart,
        ),
        ToolSpec(
            "preview_order",
            "Validate the user's cart and generate an expiring, single-use confirmation_id.",
            PreviewOrderInput,
            _h_preview_order,
        ),
        ToolSpec(
            "place_order",
            "Place an order using a valid, unused confirmation_id (and high_value_confirmed=true if > ₹2,000).",
            PlaceOrderInput,
            _h_place_order,
        ),
        ToolSpec(
            "track_order",
            "Return the current status and event timeline of an order owned by the user.",
            TrackOrderInput,
            _h_track_order,
        ),
        ToolSpec(
            "cancel_order",
            "Cancel an eligible order (placed or confirmed) owned by the user.",
            CancelOrderInput,
            _h_cancel_order,
        ),
    ]
}


def list_tool_definitions() -> list[dict[str, Any]]:
    return [spec.to_mcp_dict() for spec in MCP_TOOLS.values()]


def execute_mcp_tool(db: Session, user: User, name: str, arguments: dict[str, Any] | None) -> dict[str, Any]:
    spec = MCP_TOOLS.get(name)
    if not spec:
        return {"isError": True, "error": {"code": "UNKNOWN_TOOL", "message": f"Unknown tool '{name}'"}}

    try:
        parsed = spec.input_model.model_validate(arguments or {})
    except ValidationError as exc:
        return {"isError": True, "error": {"code": "VALIDATION_ERROR", "message": str(exc)}}

    try:
        result = spec.handler(db, user, parsed)
        return {"isError": False, "data": result}
    except CommerceError as exc:
        return {"isError": True, "error": {"code": exc.code, "message": exc.message}}
