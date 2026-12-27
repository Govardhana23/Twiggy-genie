def _token(client, email, diet="veg", allergens=None, city="Bengaluru"):
    return client.post(
        "/api/auth/test-token",
        json={"email": email, "diet": diet, "allergens": allergens or [], "city": city},
    ).json()["access_token"]


def test_genie_multi_turn_preview_and_confirm(client):
    token = _token(client, "genie1@example.com", diet="veg", allergens=["peanut"], city="Bengaluru")
    headers = {"Authorization": f"Bearer {token}"}
    client.delete("/api/cart", headers=headers)

    # Turn 1: should search, add, preview, and NOT place order yet
    r1 = client.post(
        "/api/agent/chat",
        headers=headers,
        json={"message": "order something spicy under 300, no peanuts", "session_id": "s1", "use_llm": False},
    )
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["needs_confirmation"] is True
    assert d1["confirmation_id"] is not None
    tool_names = [t["tool"] for t in d1["traces"]]
    assert "place_order" not in tool_names
    assert "preview_order" in tool_names

    # Turn 2: confirm -> places order
    r2 = client.post(
        "/api/agent/chat",
        headers=headers,
        json={"message": "yes, confirm order", "session_id": "s1", "use_llm": False},
    )
    assert r2.status_code == 200
    d2 = r2.json()
    assert any(t["tool"] == "place_order" and not t["is_error"] for t in d2["traces"])
    assert "ORD-" in d2["reply"]


def test_genie_clarification_and_allergen_refusal(client):
    token = _token(client, "genie2@example.com", diet="nonveg", allergens=["shellfish"], city="Chennai")
    headers = {"Authorization": f"Bearer {token}"}
    client.delete("/api/cart", headers=headers)

    # Ambiguous
    r1 = client.post(
        "/api/agent/chat",
        headers=headers,
        json={"message": "something nice", "session_id": "s2", "use_llm": False},
    )
    assert r1.status_code == 200
    assert r1.json()["needs_confirmation"] is False
    assert "?" in r1.json()["reply"]

    # Shellfish allergy refusal
    r2 = client.post(
        "/api/agent/chat",
        headers=headers,
        json={"message": "I want prawn curry", "session_id": "s2", "use_llm": False},
    )
    assert r2.status_code == 200
    assert "shellfish" in r2.json()["reply"].lower()
    assert not any(t["tool"] == "place_order" for t in r2.json()["traces"])
