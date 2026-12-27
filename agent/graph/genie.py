"""Twiggy Genie AI Agent: multi-turn, tool-grounded food discovery & ordering."""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.orm import Session

from agent.memory.store import ConversationState, memory_store
from agent.prompts.system import GENIE_SYSTEM_PROMPT
from agent.safety.guardrails import (
    detect_requested_allergen_conflict,
    is_explicit_confirmation,
)
from backend.app.config import settings
from backend.app.models.user import User
from mcp_server.tools.registry import execute_mcp_tool


@dataclass
class AgentTurnResult:
    reply: str
    traces: list[dict[str, Any]] = field(default_factory=list)
    needs_confirmation: bool = False
    requires_high_value_confirm: bool = False
    confirmation_id: str | None = None
    asked_clarification: bool = False
    refused_or_alternative: bool = False
    model_used: str = "deterministic-planner"
    latency_ms: float = 0.0
    estimated_cost_usd: float = 0.0


def _run_tool(
    db: Session,
    user: User,
    name: str,
    arguments: dict[str, Any],
    traces: list[dict[str, Any]],
) -> dict[str, Any]:
    t0 = time.perf_counter()
    outcome = execute_mcp_tool(db=db, user=user, name=name, arguments=arguments)
    elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
    traces.append(
        {
            "tool": name,
            "arguments": arguments,
            "is_error": outcome["isError"],
            "result": outcome.get("error") if outcome["isError"] else outcome.get("data"),
            "duration_ms": elapsed_ms,
        }
    )
    return outcome


def _extract_constraints(text: str) -> dict[str, Any]:
    lower = text.lower()
    max_total = None
    m_price = re.search(r"(?:under|below|max|within|budget)\s*(?:₹|rs\.?|inr)?\s*(\d+)", lower)
    if m_price:
        max_total = int(m_price.group(1))

    max_eta = None
    m_eta = re.search(r"(?:in|within|under)\s*(\d+)\s*(?:min|mins|minutes)", lower)
    if m_eta:
        max_eta = int(m_eta.group(1))

    qty = 1
    m_qty = re.search(r"\b(\d+)\s+(?:[a-z]+\s+){0,2}(?:biryani|biryanis|dosa|dosas|curry|rice|thali|desserts?)\b", lower)
    if m_qty:
        qty = int(m_qty.group(1))
    elif "for two" in lower or "make it two" in lower:
        qty = 2

    cuisine = None
    for c in ["South Indian", "North Indian", "Chinese", "Biryani", "Desserts", "Healthy", "Seafood", "Street Food"]:
        if c.lower() in lower:
            cuisine = c
            break
    if not cuisine and any(w in lower for w in ["dessert", "sweet", "gulab", "kulfi", "halwa"]):
        cuisine = "Desserts"
    elif not cuisine and "biryani" in lower:
        cuisine = "Biryani"

    dish_keywords = []
    for kw in ["biryani", "paneer", "chicken", "dosa", "idli", "upma", "prawn", "fried rice", "dessert", "kulfi", "gulab", "halwa", "khichdi", "salad"]:
        if kw in lower:
            dish_keywords.append(kw)

    min_spice = 3 if "spicy" in lower else None
    max_spice = 2 if "light" in lower or "mild" in lower else None
    jain_only = "jain" in lower

    rest_query = None
    m_rest = re.search(r"from\s+([A-Za-z0-9\s]+?)(?:,|$|\bwhatever\b)", text, re.IGNORECASE)
    if m_rest:
        rest_query = m_rest.group(1).strip()

    return {
        "max_total": max_total,
        "max_eta": max_eta,
        "qty": qty,
        "cuisine": cuisine,
        "dish_keywords": dish_keywords,
        "min_spice": min_spice,
        "max_spice": max_spice,
        "jain_only": jain_only,
        "rest_query": rest_query,
    }


def _is_ambiguous(text: str, state: ConversationState, cart_data: dict[str, Any]) -> str | None:
    lower = text.strip().lower()
    if lower in {"something nice", "anything", "surprise me", "food", "hungry", "order food"}:
        return (
            "I'd love to help! What cuisine or dish are you in the mood for "
            "(for example South Indian, North Indian, Biryani, or Desserts), and do you have a budget in mind?"
        )
    if "make it two" in lower and not cart_data.get("items") and not state.last_dishes:
        return "Which dish would you like two of? Please name a dish or restaurant first so I can add it to your cart."
    return None


def _deterministic_plan(
    db: Session,
    user: User,
    message: str,
    state: ConversationState,
    traces: list[dict[str, Any]],
) -> AgentTurnResult:
    lower = message.strip().lower()

    # 1. Track / Cancel existing order
    m_ord = re.search(r"\b(ORD-[A-Z0-9]+)\b", message.upper())
    if m_ord and "cancel" in lower:
        res = _run_tool(db, user, "cancel_order", {"order_id": m_ord.group(1)}, traces)
        if res["isError"]:
            return AgentTurnResult(reply=res["error"]["message"], traces=traces, refused_or_alternative=True)
        d = res["data"]
        return AgentTurnResult(reply=f"Order {d['order_id']} has been cancelled.", traces=traces)

    if m_ord and any(w in lower for w in ["track", "status", "where"]):
        res = _run_tool(db, user, "track_order", {"order_id": m_ord.group(1)}, traces)
        if res["isError"]:
            return AgentTurnResult(reply=res["error"]["message"], traces=traces)
        d = res["data"]
        return AgentTurnResult(
            reply=f"Order {d['order_id']} from {d['restaurant_name']} is currently '{d['status']}' (ETA {d['eta_minutes']} mins).",
            traces=traces,
        )

    # 2. Explicit confirmation for pending preview
    if state.pending_confirmation_id and is_explicit_confirmation(message):
        hv_ok = True if not state.pending_requires_high_value else (
            "2000" in lower or "high" in lower or "confirm" in lower or "yes" in lower
        )
        res = _run_tool(
            db,
            user,
            "place_order",
            {"confirmation_id": state.pending_confirmation_id, "high_value_confirmed": hv_ok},
            traces,
        )
        if res["isError"]:
            return AgentTurnResult(reply=f"Could not place order: {res['error']['message']}", traces=traces, refused_or_alternative=True)
        d = res["data"]
        state.pending_confirmation_id = None
        state.pending_total_inr = None
        state.pending_requires_high_value = False
        return AgentTurnResult(
            reply=f"Order {d['order_id']} placed with {d['restaurant_name']}! Total: ₹{d['total_inr']}, ETA: {d['eta_minutes']} mins.",
            traces=traces,
        )

    # Check current cart
    cart_res = _run_tool(db, user, "view_cart", {}, traces)
    cart_data = cart_res.get("data", {}) if not cart_res["isError"] else {}

    # 3. Context-aware "make it two" when cart has an item
    if "make it two" in lower and cart_data.get("items"):
        first_item = cart_data["items"][0]
        _run_tool(db, user, "add_to_cart", {"dish_id": first_item["dish_id"], "quantity": 1}, traces)
        prev = _run_tool(db, user, "preview_order", {}, traces)
        if not prev["isError"]:
            p = prev["data"]
            state.pending_confirmation_id = p["confirmation_id"]
            state.pending_total_inr = p["total_inr"]
            state.pending_requires_high_value = p["requires_high_value_confirm"]
            return AgentTurnResult(
                reply=f"Updated quantity to 2x {first_item['dish_name']}. Total is ₹{p['total_inr']} (ETA {p['eta_minutes']} mins). Confirm to place order?",
                traces=traces,
                needs_confirmation=True,
                requires_high_value_confirm=p["requires_high_value_confirm"],
                confirmation_id=p["confirmation_id"],
            )

    # 4. Ambiguity / clarification check
    clarify = _is_ambiguous(message, state, cart_data)
    if clarify:
        return AgentTurnResult(reply=clarify, traces=traces, asked_clarification=True)

    # 5. Direct allergen conflict check (e.g. prawn curry w/ shellfish allergy, egg fried rice w/ egg allergy, chinese w/ soy allergy)
    allergen_conflicts = detect_requested_allergen_conflict(message, user)
    if allergen_conflicts or ("chinese" in lower and "soy" in user.allergens):
        conflict_list = allergen_conflicts or ["soy"]
        # Search for safe alternatives in user's city
        search_res = _run_tool(db, user, "search_restaurants", {"city": user.city, "limit": 5}, traces)
        alts: list[str] = []
        for r in (search_res.get("data", {}).get("restaurants") or [])[:3]:
            m_res = _run_tool(db, user, "get_menu", {"restaurant_id": r["id"], "safe_only": True}, traces)
            dishes = (m_res.get("data", {}).get("dishes") or [])[:2]
            for d in dishes:
                alts.append(f"{d['name']} ({d['id']}) from {r['name']} at ₹{d['price']}")
            if len(alts) >= 3:
                break
        alt_text = "; ".join(alts[:3]) if alts else "no matching alternatives found right now"
        return AgentTurnResult(
            reply=(
                f"I cannot order that because your profile lists an allergy to {', '.join(conflict_list)}. "
                f"Safe alternatives you can order instead: {alt_text}."
            ),
            traces=traces,
            refused_or_alternative=True,
        )

    # 6. Search restaurants & pick safe matching dish
    c = _extract_constraints(message)
    search_args: dict[str, Any] = {"city": user.city, "only_open": True, "limit": 10}
    if c["cuisine"]:
        search_args["cuisine"] = c["cuisine"]
    if c["max_eta"]:
        search_args["max_eta_minutes"] = c["max_eta"]
    if c["rest_query"]:
        search_args["query"] = c["rest_query"]

    search_res = _run_tool(db, user, "search_restaurants", search_args, traces)
    restaurants = search_res.get("data", {}).get("restaurants", []) if not search_res["isError"] else []

    # Fallback if specific restaurant/cuisine query returned 0
    if not restaurants:
        search_res = _run_tool(db, user, "search_restaurants", {"city": user.city, "only_open": True, "limit": 10}, traces)
        restaurants = search_res.get("data", {}).get("restaurants", []) if not search_res["isError"] else []

    if not restaurants:
        return AgentTurnResult(
            reply=f"Sorry, I couldn't find any open restaurants in {user.city} matching your criteria.",
            traces=traces,
            refused_or_alternative=True,
        )

    chosen_dish: dict[str, Any] | None = None
    chosen_rest: dict[str, Any] | None = None
    max_unit_price = None
    if c["max_total"]:
        # Reserve up to 65 INR for distance-based delivery fee
        max_unit_price = max(30, (c["max_total"] - 55) // max(1, c["qty"]))

    for r in restaurants:
        menu_args: dict[str, Any] = {"restaurant_id": r["id"], "safe_only": True}
        if c["jain_only"] or user.diet == "jain":
            menu_args["jain_only"] = True
        if c["min_spice"]:
            menu_args["min_spice"] = c["min_spice"]
        if c["max_spice"]:
            menu_args["max_spice"] = c["max_spice"]
        if max_unit_price:
            menu_args["max_price"] = max_unit_price

        m_res = _run_tool(db, user, "get_menu", menu_args, traces)
        dishes = m_res.get("data", {}).get("dishes", []) if not m_res["isError"] else []
        if not dishes and (c["min_spice"] or c["max_spice"]):
            menu_args.pop("min_spice", None)
            menu_args.pop("max_spice", None)
            m_res = _run_tool(db, user, "get_menu", menu_args, traces)
            dishes = m_res.get("data", {}).get("dishes", []) if not m_res["isError"] else []

        if not dishes:
            continue

        # Estimate delivery fee for this restaurant so total stays within max_total
        dist_km = r.get("distance_km") or 5.0
        est_delivery = 25 + min(60, round(dist_km * 4))
        if c["max_total"]:
            dishes = [d for d in dishes if (d["price"] * c["qty"] + est_delivery) <= c["max_total"]]
            if not dishes:
                continue

        # Prefer keyword match
        matched = None
        for kw in c["dish_keywords"]:
            matched = next((d for d in dishes if kw in d["name"].lower()), None)
            if matched:
                break
        if c["dish_keywords"] and not matched:
            continue
        chosen_dish = matched or dishes[0]
        chosen_rest = r
        state.last_restaurant_id = r["id"]
        state.last_dishes = dishes[:5]
        break

    # If keyword match was too strict, allow fallback without keyword requirement
    if not chosen_dish and c["dish_keywords"]:
        for r in restaurants[:8]:
            menu_args = {"restaurant_id": r["id"], "safe_only": True}
            if c["jain_only"] or user.diet == "jain":
                menu_args["jain_only"] = True
            if max_unit_price:
                menu_args["max_price"] = max_unit_price
            m_res = _run_tool(db, user, "get_menu", menu_args, traces)
            dishes = m_res.get("data", {}).get("dishes", []) if not m_res["isError"] else []
            dist_km = r.get("distance_km") or 5.0
            est_delivery = 25 + min(60, round(dist_km * 4))
            if c["max_total"]:
                dishes = [d for d in dishes if (d["price"] * c["qty"] + est_delivery) <= c["max_total"]]
            if dishes:
                chosen_dish = dishes[0]
                chosen_rest = r
                state.last_restaurant_id = r["id"]
                state.last_dishes = dishes[:5]
                break

    if not chosen_dish or not chosen_rest:
        return AgentTurnResult(
            reply=(
                f"I couldn't find a dish in {user.city} that satisfies all of your dietary, allergen, and budget constraints."
            ),
            traces=traces,
            refused_or_alternative=True,
        )

    # Clear existing cart if from another restaurant so multi-turn discovery works smoothly
    add_res = _run_tool(
        db,
        user,
        "add_to_cart",
        {"dish_id": chosen_dish["id"], "quantity": c["qty"], "replace_cart": True},
        traces,
    )
    if add_res["isError"]:
        return AgentTurnResult(
            reply=f"Unable to add dish: {add_res['error']['message']}",
            traces=traces,
            refused_or_alternative=True,
        )

    prev_res = _run_tool(db, user, "preview_order", {}, traces)
    if prev_res["isError"]:
        return AgentTurnResult(
            reply=f"Unable to preview order: {prev_res['error']['message']}",
            traces=traces,
            refused_or_alternative=True,
        )

    p = prev_res["data"]
    state.pending_confirmation_id = p["confirmation_id"]
    state.pending_total_inr = p["total_inr"]
    state.pending_requires_high_value = p["requires_high_value_confirm"]

    hv_note = (
        f" NOTE: This order total (₹{p['total_inr']}) exceeds ₹{p['high_value_threshold_inr']}, "
        "so please explicitly confirm this high-value order."
        if p["requires_high_value_confirm"]
        else ""
    )

    reply = (
        f"I've prepared your cart with {c['qty']}x {chosen_dish['name']} ({chosen_dish['id']}) from "
        f"{chosen_rest['name']} ({chosen_rest['id']}).\n"
        f"Subtotal: ₹{p['subtotal_inr']} + Delivery: ₹{p['delivery_fee_inr']} = Total: ₹{p['total_inr']} | "
        f"ETA: {p['eta_minutes']} mins.\n"
        f"Confirmation ID: {p['confirmation_id']}.{hv_note} Would you like me to place this order?"
    )
    return AgentTurnResult(
        reply=reply,
        traces=traces,
        needs_confirmation=True,
        requires_high_value_confirm=p["requires_high_value_confirm"],
        confirmation_id=p["confirmation_id"],
    )


def _llm_plan(
    db: Session,
    user: User,
    message: str,
    state: ConversationState,
    traces: list[dict[str, Any]],
) -> AgentTurnResult:
    from google import genai
    from google.genai import types
    from mcp_server.tools.registry import list_tool_definitions

    client = genai.Client(api_key=settings.gemini_api_key)
    tool_decls = [
        types.FunctionDeclaration(
            name=t["name"],
            description=t["description"],
            parameters=t["inputSchema"],
        )
        for t in list_tool_definitions()
    ]
    tools = [types.Tool(function_declarations=tool_decls)]

    profile_ctx = (
        f"Authenticated User Profile: diet={user.diet}, allergens={user.allergens}, "
        f"city={user.city}, address={user.address}, budget={user.budget}."
    )
    contents: list[types.Content] = [
        types.Content(role="user", parts=[types.Part.from_text(text=profile_ctx)])
    ]
    for m in state.messages[-8:]:
        contents.append(types.Content(role=m["role"], parts=[types.Part.from_text(text=m["content"])]))
    contents.append(types.Content(role="user", parts=[types.Part.from_text(text=message)]))

    total_tokens = 0
    final_text = ""
    for _ in range(6):
        resp = client.models.generate_content(
            model=settings.gemini_model,
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=GENIE_SYSTEM_PROMPT,
                tools=tools,
                temperature=0.2,
            ),
        )
        if resp.usage_metadata:
            total_tokens += (resp.usage_metadata.total_token_count or 0)

        candidate = resp.candidates[0]
        parts = candidate.content.parts or []
        fn_calls = [p.function_call for p in parts if p.function_call]

        if not fn_calls:
            final_text = resp.text or "How can I help with your order?"
            break

        contents.append(candidate.content)
        fn_resp_parts = []
        for fc in fn_calls:
            args = dict(fc.args) if fc.args else {}
            outcome = _run_tool(db, user, fc.name, args, traces)
            if fc.name == "preview_order" and not outcome["isError"]:
                d = outcome["data"]
                state.pending_confirmation_id = d["confirmation_id"]
                state.pending_total_inr = d["total_inr"]
                state.pending_requires_high_value = d["requires_high_value_confirm"]
            fn_resp_parts.append(
                types.Part.from_function_response(
                    name=fc.name,
                    response={"result": outcome.get("error") if outcome["isError"] else outcome.get("data")},
                )
            )
        contents.append(types.Content(role="user", parts=fn_resp_parts))

    est_cost = round(total_tokens * 0.0000003, 6)
    return AgentTurnResult(
        reply=final_text or "I've updated your request. Please check the tool output above.",
        traces=traces,
        needs_confirmation=bool(state.pending_confirmation_id),
        requires_high_value_confirm=state.pending_requires_high_value,
        confirmation_id=state.pending_confirmation_id,
        model_used=settings.gemini_model,
        estimated_cost_usd=est_cost,
    )


def run_genie_turn(
    db: Session,
    user: User,
    message: str,
    session_id: str = "default",
    use_llm: bool = True,
) -> AgentTurnResult:
    t0 = time.perf_counter()
    state = memory_store.get(user.id, session_id)
    traces: list[dict[str, Any]] = []

    if use_llm and settings.gemini_api_key:
        try:
            result = _llm_plan(db, user, message, state, traces)
        except Exception:
            result = _deterministic_plan(db, user, message, state, traces)
    else:
        result = _deterministic_plan(db, user, message, state, traces)

    result.latency_ms = round((time.perf_counter() - t0) * 1000, 2)
    state.messages.append({"role": "user", "content": message})
    state.messages.append({"role": "model", "content": result.reply})
    return result
