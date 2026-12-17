import os
from datetime import datetime

os.environ["DATABASE_URL"] = "sqlite:///./test.db"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.db import Base, engine  # noqa: E402
from app.deps import utcnow  # noqa: E402
from app.main import app  # noqa: E402
from app.seed import seed  # noqa: E402

NOW = datetime(2027, 3, 1, 9, 0)  # Monday


@pytest.fixture()
def clock():
    state = {"now": NOW}
    app.dependency_overrides[utcnow] = lambda: state["now"]
    yield state
    app.dependency_overrides.clear()


@pytest.fixture()
def client(clock):
    Base.metadata.drop_all(engine)
    seed()
    with TestClient(app) as c:
        yield c
    Base.metadata.drop_all(engine)


def auth(client, email="user@test.ua", password="password123"):
    client.post("/api/auth/register", json={"name": "Тест", "email": email, "phone": "+380501112233",
                                            "password": password, "consent": True})
    token = client.post("/api/auth/login", json={"email": email, "password": password}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def admin(client):
    token = client.post("/api/auth/login", json={"email": "admin@codesk.ua", "password": "admin12345"}).json()
    return {"Authorization": f"Bearer {token['access_token']}"}
