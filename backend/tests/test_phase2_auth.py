import uuid


def test_register_login_and_profile_update(client):
    email = f"user_{uuid.uuid4().hex[:8]}@example.com"
    reg = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "name": "Aarav",
            "password": "StrongPassword123",
            "diet": "veg",
            "allergens": ["Peanut", "Dairy"],
            "city": "Bengaluru",
            "address": "Koramangala",
            "budget": 500,
        },
    )
    assert reg.status_code == 201, reg.text
    data = reg.json()
    assert "access_token" in data
    assert data["user"]["email"] == email
    assert data["user"]["allergens"] == ["dairy", "peanut"]

    # Login with wrong password fails
    bad_login = client.post("/api/auth/login", json={"email": email, "password": "wrong"})
    assert bad_login.status_code == 401

    # Login with right password succeeds
    login = client.post("/api/auth/login", json={"email": email, "password": "StrongPassword123"})
    assert login.status_code == 200
    token = login.json()["access_token"]

    # /me requires auth
    assert client.get("/api/auth/me").status_code == 401
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["city"] == "Bengaluru"

    # Update profile
    upd = client.put(
        "/api/auth/profile",
        headers={"Authorization": f"Bearer {token}"},
        json={"diet": "jain", "city": "Mumbai", "budget": 800},
    )
    assert upd.status_code == 200
    assert upd.json()["diet"] == "jain"
    assert upd.json()["city"] == "Mumbai"
    assert upd.json()["budget"] == 800


def test_test_token_and_user_isolation(client):
    t1 = client.post(
        "/api/auth/test-token",
        json={"email": "iso1@example.com", "diet": "veg", "allergens": [], "city": "Bengaluru"},
    ).json()["access_token"]
    t2 = client.post(
        "/api/auth/test-token",
        json={"email": "iso2@example.com", "diet": "veg", "allergens": [], "city": "Bengaluru"},
    ).json()["access_token"]

    # User 1 adds D0001 (veg, no allergens, R001 open)
    r = client.post(
        "/api/cart/items",
        headers={"Authorization": f"Bearer {t1}"},
        json={"dish_id": "D0001", "quantity": 1, "replace_cart": True},
    )
    assert r.status_code == 200

    # User 2's cart must remain empty
    c2 = client.get("/api/cart", headers={"Authorization": f"Bearer {t2}"})
    assert c2.status_code == 200
    assert c2.json()["items"] == []
