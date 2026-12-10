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
