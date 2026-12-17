def test_register_login_me_and_duplicate_email(test_env):
    client, _ = test_env

    # Weak password rejected
    bad_pw = client.post(
        "/api/auth/register",
        json={"name": "Alice", "email": "alice@uni.edu", "password": "weak"},
    )
    assert bad_pw.status_code in (400, 422)

    # Register success
    reg = client.post(
        "/api/auth/register",
        json={"name": "Alice Researcher", "email": "alice@uni.edu", "password": "Password123"},
    )
    assert reg.status_code == 201
    data = reg.json()
    assert data["access_token"]
    assert data["user"]["email"] == "alice@uni.edu"

    # Duplicate email prevented
    dup = client.post(
        "/api/auth/register",
        json={"name": "Alice Two", "email": "alice@uni.edu", "password": "Password123"},
    )
    assert dup.status_code == 409

    # Login invalid password
    bad_login = client.post(
        "/api/auth/login",
        json={"email": "alice@uni.edu", "password": "WrongPassword1"},
    )
    assert bad_login.status_code == 401

    # Login valid
    login = client.post(
        "/api/auth/login",
        json={"email": "alice@uni.edu", "password": "Password123"},
    )
    assert login.status_code == 200
    token = login.json()["access_token"]

    # /me protected
    unauth = client.get("/api/auth/me")
    assert unauth.status_code == 401

    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["email"] == "alice@uni.edu"
    assert "password_hash" not in me.json()
