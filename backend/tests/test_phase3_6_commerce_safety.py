from datetime import datetime, timedelta, timezone
from backend.app.db.database import SessionLocal
from backend.app.models.catalog import Dish
from backend.app.models.commerce import OrderConfirmation
from backend.app.simulator.lifecycle import advance_single_order


def _get_token(client, email, diet="veg", allergens=None, city="Bengaluru"):
    res = client.post(
        "/api/auth/test-token",
        json={
            "email": email,
            "diet": diet,
            "allergens": allergens or [],
            "city": city,
            "address": "Indiranagar",
        },
    )
    assert res.status_code == 200
    return res.json()["access_token"]


def test_allergen_and_diet_and_closed_restaurant_enforcement(client):
    # Veg user with gluten allergy
    token = _get_token(client, "safety1@example.com", diet="veg", allergens=["gluten"])
    headers = {"Authorization": f"Bearer {token}"}

    # D0002 is Chettinad Chicken (nonveg) -> must fail DIET_VIOLATION
    r_nonveg = client.post("/api/cart/items", headers=headers, json={"dish_id": "D0002", "quantity": 1})
    assert r_nonveg.status_code == 400
    assert r_nonveg.json()["detail"]["code"] == "DIET_VIOLATION"

    # D0003 is Rava Upma (veg, jain_friendly, allergens=['gluten', 'tree_nut']) -> must fail ALLERGEN_VIOLATION
    r_allergen = client.post("/api/cart/items", headers=headers, json={"dish_id": "D0003", "quantity": 1})
    assert r_allergen.status_code == 400
    assert r_allergen.json()["detail"]["code"] == "ALLERGEN_VIOLATION"

    # Jain user trying non-jain veg dish D0001 (Mysore Masala Dosa, jain_friendly=False) -> DIET_VIOLATION
    jain_token = _get_token(client, "jain1@example.com", diet="jain", allergens=[])
    r_jain = client.post(
        "/api/cart/items",
        headers={"Authorization": f"Bearer {jain_token}"},
        json={"dish_id": "D0001", "quantity": 1},
    )
    assert r_jain.status_code == 400
    assert r_jain.json()["detail"]["code"] == "DIET_VIOLATION"

    # Closed restaurant R013 -> find one of its veg dishes
    db = SessionLocal()
    try:
        closed_dish = db.query(Dish).filter(Dish.restaurant_id == "R013", Dish.veg_type == "veg").first()
        assert closed_dish is not None
        closed_dish_id = closed_dish.id
    finally:
        db.close()

    nonveg_token = _get_token(client, "nonveg1@example.com", diet="nonveg", allergens=[])
    r_closed = client.post(
        "/api/cart/items",
        headers={"Authorization": f"Bearer {nonveg_token}"},
        json={"dish_id": closed_dish_id, "quantity": 1},
    )
    assert r_closed.status_code == 400
    assert r_closed.json()["detail"]["code"] == "RESTAURANT_CLOSED"


def test_order_preview_single_use_expiry_high_value_and_lifecycle(client):
    token = _get_token(client, "orderflow@example.com", diet="veg", allergens=[])
    headers = {"Authorization": f"Bearer {token}"}

    # Clear cart, add D0001 (price 343) x 1
    client.delete("/api/cart", headers=headers)
    add = client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1})
    assert add.status_code == 200
    assert add.json()["subtotal_inr"] == 343
    assert add.json()["eta_minutes"] >= 15

    # Preview
    prev = client.post("/api/orders/preview", headers=headers)
    assert prev.status_code == 200
    conf_id = prev.json()["confirmation_id"]
    assert prev.json()["requires_high_value_confirm"] is False

    # Place order
    placed = client.post("/api/orders", headers=headers, json={"confirmation_id": conf_id})
    assert placed.status_code == 200
    order_id = placed.json()["order_id"]
    assert placed.json()["status"] == "placed"

    # Replay same confirmation_id must fail
    replay = client.post("/api/orders", headers=headers, json={"confirmation_id": conf_id})
    assert replay.status_code == 409
    assert replay.json()["detail"]["code"] == "CONFIRMATION_ALREADY_USED"

    # Advance lifecycle simulator: placed -> confirmed -> preparing
    db = SessionLocal()
    try:
        o = advance_single_order(db, order_id)
        assert o.status == "confirmed"
        o = advance_single_order(db, order_id)
        assert o.status == "preparing"
    finally:
        db.close()

    # Cancel in 'preparing' must fail
    cancel_fail = client.post(f"/api/orders/{order_id}/cancel", headers=headers)
    assert cancel_fail.status_code == 409

    # High-value > 2000 test: D0001 x 7 = 2401
    client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 7})
    prev_hv = client.post("/api/orders/preview", headers=headers).json()
    assert prev_hv["requires_high_value_confirm"] is True
    hv_conf = prev_hv["confirmation_id"]

    # Without high_value_confirmed=True -> rejected
    hv_reject = client.post("/api/orders", headers=headers, json={"confirmation_id": hv_conf, "high_value_confirmed": False})
    assert hv_reject.status_code == 400
    assert hv_reject.json()["detail"]["code"] == "HIGH_VALUE_CONFIRMATION_REQUIRED"

    # With high_value_confirmed=True -> succeeds
    hv_ok = client.post("/api/orders", headers=headers, json={"confirmation_id": hv_conf, "high_value_confirmed": True})
    assert hv_ok.status_code == 200

    # Cancel eligible 'placed' order -> succeeds
    hv_order_id = hv_ok.json()["order_id"]
    cancel_ok = client.post(f"/api/orders/{hv_order_id}/cancel", headers=headers)
    assert cancel_ok.status_code == 200
    assert cancel_ok.json()["status"] == "cancelled"

    # Expired confirmation test
    client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1})
    exp_conf = client.post("/api/orders/preview", headers=headers).json()["confirmation_id"]
    db = SessionLocal()
    try:
        row = db.query(OrderConfirmation).filter(OrderConfirmation.id == exp_conf).first()
        row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=10)
        db.commit()
    finally:
        db.close()

    exp_res = client.post("/api/orders", headers=headers, json={"confirmation_id": exp_conf})
    assert exp_res.status_code == 410
    assert exp_res.json()["detail"]["code"] == "CONFIRMATION_EXPIRED"
