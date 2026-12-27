def _mcp_call(client, token, method, params=None, req_id=1):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return client.post(
        "/mcp",
        headers=headers,
        json={"jsonrpc": "2.0", "id": req_id, "method": method, "params": params or {}},
    )


def test_mcp_requires_bearer_and_lists_all_8_tools(client):
    unauth = _mcp_call(client, None, "tools/list")
    assert unauth.status_code == 401

    token = client.post(
        "/api/auth/test-token",
        json={"email": "mcpuser@example.com", "diet": "veg", "allergens": [], "city": "Bengaluru"},
    ).json()["access_token"]

    init_res = _mcp_call(client, token, "initialize", {"protocolVersion": "2025-03-26"})
    assert init_res.status_code == 200
    assert init_res.json()["result"]["serverInfo"]["name"] == "twiggy-genie-mcp"

    list_res = _mcp_call(client, token, "tools/list")
    assert list_res.status_code == 200
    names = {t["name"] for t in list_res.json()["result"]["tools"]}
    assert names == {
        "search_restaurants",
        "get_menu",
        "add_to_cart",
        "view_cart",
        "preview_order",
        "place_order",
        "track_order",
        "cancel_order",
    }


def test_mcp_full_order_lifecycle_via_8_tools(client):
    token = client.post(
        "/api/auth/test-token",
        json={"email": "mcpflow@example.com", "diet": "veg", "allergens": [], "city": "Bengaluru"},
    ).json()["access_token"]
    client.delete("/api/cart", headers={"Authorization": f"Bearer {token}"})

    s = _mcp_call(client, token, "tools/call", {"name": "search_restaurants", "arguments": {"city": "Bengaluru"}})
    assert s.json()["result"]["isError"] is False
    assert s.json()["result"]["structuredContent"]["count"] > 0

    m = _mcp_call(client, token, "tools/call", {"name": "get_menu", "arguments": {"restaurant_id": "R001"}})
    assert m.json()["result"]["isError"] is False
    assert len(m.json()["result"]["structuredContent"]["dishes"]) > 0

    a = _mcp_call(client, token, "tools/call", {"name": "add_to_cart", "arguments": {"dish_id": "D0001", "quantity": 1}})
    assert a.json()["result"]["isError"] is False

    v = _mcp_call(client, token, "tools/call", {"name": "view_cart", "arguments": {}})
    assert v.json()["result"]["structuredContent"]["subtotal_inr"] == 343

    p = _mcp_call(client, token, "tools/call", {"name": "preview_order", "arguments": {}})
    conf_id = p.json()["result"]["structuredContent"]["confirmation_id"]

    pl = _mcp_call(client, token, "tools/call", {"name": "place_order", "arguments": {"confirmation_id": conf_id}})
    order_id = pl.json()["result"]["structuredContent"]["order_id"]

    tr = _mcp_call(client, token, "tools/call", {"name": "track_order", "arguments": {"order_id": order_id}})
    assert tr.json()["result"]["structuredContent"]["status"] == "placed"

    ca = _mcp_call(client, token, "tools/call", {"name": "cancel_order", "arguments": {"order_id": order_id}})
    assert ca.json()["result"]["structuredContent"]["status"] == "cancelled"
