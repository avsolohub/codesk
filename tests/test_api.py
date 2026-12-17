import base64
import json
from datetime import datetime

from app.db import SessionLocal
from app.security import liqpay_signature
from app.services import expire_no_shows
from tests.conftest import admin, auth

SLOT = {"space_id": 1, "starts_at": "2027-03-01T10:00:00", "ends_at": "2027-03-01T12:00:00"}


def pay(client, booking_id, status="success"):
    data = base64.b64encode(json.dumps({"order_id": str(booking_id), "status": status}).encode()).decode()
    return client.post("/api/payments/liqpay/callback", json={"data": data, "signature": liqpay_signature(data)})


def test_health_and_index(client):
    assert client.get("/health").json() == {"status": "ok"}
    assert "CoDesk" in client.get("/").text


def test_register_requires_consent_and_unique_email(client):
    body = {"name": "Іван", "email": "a@b.ua", "phone": "+380501112233", "password": "password123", "consent": False}
    assert client.post("/api/auth/register", json=body).status_code == 422
    body["consent"] = True
    assert client.post("/api/auth/register", json=body).status_code == 201
    assert client.post("/api/auth/register", json=body).status_code == 409


def test_login_lockout_after_five_failures(client, clock):
    auth(client)
    for _ in range(5):
        assert client.post("/api/auth/login", json={"email": "user@test.ua", "password": "wrong-pass"}).status_code == 401
    ok = {"email": "user@test.ua", "password": "password123"}
    assert client.post("/api/auth/login", json=ok).status_code == 423
    clock["now"] = datetime(2027, 3, 1, 9, 16)
    assert client.post("/api/auth/login", json=ok).status_code == 200


def test_locations_and_map(client):
    locs = client.get("/api/locations").json()
    assert locs[0]["free_now"] == 14
    spaces = client.get("/api/locations/1/map", params={"starts_at": SLOT["starts_at"], "ends_at": SLOT["ends_at"],
                                                        "type": "meeting_room"}).json()
    assert {s["code"] for s in spaces} == {"M1", "M2"}
    assert all(s["status"] == "free" for s in spaces)


def test_booking_prevents_double_booking(client):
    h1, h2 = auth(client), auth(client, "other@test.ua")
    r = client.post("/api/bookings", json=SLOT, headers=h1)
    assert r.status_code == 201 and r.json()["price"] == "120.00" and r.json()["status"] == "pending"
    overlap = {**SLOT, "starts_at": "2027-03-01T11:00:00", "ends_at": "2027-03-01T13:00:00"}
    assert client.post("/api/bookings", json=overlap, headers=h2).status_code == 422
    after = {**SLOT, "starts_at": "2027-03-01T12:00:00", "ends_at": "2027-03-01T13:00:00"}
    assert client.post("/api/bookings", json=after, headers=h2).status_code == 201


def test_hold_expires_after_10_minutes(client, clock):
    h1, h2 = auth(client), auth(client, "other@test.ua")
    client.post("/api/bookings", json=SLOT, headers=h1)
    clock["now"] = datetime(2027, 3, 1, 9, 11)
    assert client.post("/api/bookings", json=SLOT, headers=h2).status_code == 201


def test_payment_callback_signature_and_idempotency(client):
    h = auth(client)
    bid = client.post("/api/bookings", json=SLOT, headers=h).json()["id"]
    assert client.post("/api/payments/liqpay/callback", json={"data": "e30=", "signature": "bad"}).status_code == 400
    assert pay(client, bid).json()["status"] == "confirmed"
    assert pay(client, bid).json()["status"] == "confirmed"


def test_cancel_refund_and_waitlist(client, clock):
    h, h2 = auth(client), auth(client, "other@test.ua")
    bid = client.post("/api/bookings", json=SLOT, headers=h).json()["id"]
    pay(client, bid)
    assert client.post("/api/waitlist", json=SLOT, headers=h2).status_code == 201
    clock["now"] = datetime(2027, 3, 1, 9, 30)  # < 2 h before start -> 50 %
    r = client.post(f"/api/bookings/{bid}/cancel", headers=h)
    assert r.json()["status"] == "cancelled" and r.json()["refund"] == "60.00"
    assert client.post(f"/api/bookings/{bid}/cancel", headers=h).status_code == 422


def test_checkin_window_and_no_show(client, clock):
    h = auth(client)
    b = client.post("/api/bookings", json=SLOT, headers=h).json()
    pay(client, b["id"])
    assert client.post("/api/checkin", json={"qr_token": b["qr_token"]}).status_code == 403
    clock["now"] = datetime(2027, 3, 1, 9, 50)
    assert client.post("/api/checkin", json={"qr_token": b["qr_token"]}).json()["status"] == "checked_in"

    other = {**SLOT, "space_id": 2}
    b2 = client.post("/api/bookings", json=other, headers=h).json()
    pay(client, b2["id"])
    with SessionLocal() as db:
        assert expire_no_shows(db, datetime(2027, 3, 1, 10, 20)) == 1


def test_staff_only_operations(client):
    user = auth(client)
    assert client.post("/api/locations", json={"name": "X", "address": "Y"}, headers=user).status_code == 403
    adm = admin(client)
    loc = client.post("/api/locations", json={"name": "CoDesk Північ", "address": "Харків"}, headers=adm).json()
    space = client.post(f"/api/locations/{loc['id']}/spaces", headers=adm,
                        json={"code": "B1", "type": "hot_desk", "hourly_price": "50"}).json()
    client.post("/api/bookings", json={**SLOT, "space_id": space["id"]}, headers=user)
    assert client.delete(f"/api/spaces/{space['id']}", headers=adm).status_code == 409
    assert client.get("/api/locations/1/dashboard", headers=adm).json()["total_spaces"] == 14
