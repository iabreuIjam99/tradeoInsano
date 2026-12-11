def test_setup_once(client):
    first = client.post("/api/auth/setup", json={"password": "secreto123"})
    assert first.status_code == 201
    assert client.post("/api/auth/setup", json={"password": "otra"}).status_code == 409


def test_login_and_me(client):
    client.post("/api/auth/setup", json={"password": "secreto123"})
    bad = client.post("/api/auth/login", json={"password": "mala"})
    assert bad.status_code == 401
    ok = client.post("/api/auth/login", json={"password": "secreto123"})
    token = ok.json()["access_token"]
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200 and me.json()["username"] == "owner"


def test_me_requires_token(client):
    assert client.get("/api/auth/me").status_code == 401


def test_auth_status_is_public(client):
    assert client.get("/api/auth/status").json() == {"configured": False}

    client.post("/api/auth/setup", json={"password": "secreto123"})

    assert client.get("/api/auth/status").json() == {"configured": True}


def test_login_rate_limit_returns_429(client):
    client.post("/api/auth/setup", json={"password": "secreto123"})

    for _ in range(5):
        resp = client.post("/api/auth/login", json={"password": "mala"})
        assert resp.status_code == 401

    resp = client.post("/api/auth/login", json={"password": "mala"})
    assert resp.status_code == 429
    assert int(resp.headers["Retry-After"]) >= 1


def test_login_success_not_affected_by_limiter(client):
    client.post("/api/auth/setup", json={"password": "secreto123"})

    for _ in range(4):
        assert (
            client.post("/api/auth/login", json={"password": "mala"}).status_code
            == 401
        )

    resp = client.post("/api/auth/login", json={"password": "secreto123"})
    assert resp.status_code == 200
    assert resp.json()["access_token"]
