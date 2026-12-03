"""Толық жалдау циклі, онлайн брондау, рұқсаттар және API."""
from datetime import timedelta

import pytest

from app import db, rental


def _free_car_and_customer(app, days=3):
    with app.app_context():
        start = db.now() + timedelta(days=40)
        s, e = db.iso(start), db.iso(start + timedelta(days=days))
        car = rental.available_cars(s, e, "econom")[0]
        cust = db.query("SELECT * FROM customers WHERE full_name LIKE 'Нұрланов%'", one=True)
        return car, cust, s, e


def test_full_rental_cycle(app):
    car, cust, s, e = _free_car_and_customer(app)
    with app.app_context():
        bid = rental.create_booking(car["id"], cust["id"], s, e, ["gps"], 1, 2, 2)
        with pytest.raises(rental.RentalError):                       # қос брондау
            rental.create_booking(car["id"], cust["id"], s, e, [], 1, 1, 2)
        with pytest.raises(rental.RentalError):                       # төлемсіз беруге болмайды
            rental.checkout(bid, car["mileage"], 100, "")
        b = db.query("SELECT * FROM bookings WHERE id=?", (bid,), one=True)
        db.execute("INSERT INTO payments (booking_id, amount, kind, method, ts) VALUES (?,?, 'rental', 'kaspi', ?)", (bid, b["total"], db.now_iso()))
        db.execute("INSERT INTO payments (booking_id, amount, kind, method, ts) VALUES (?,?, 'deposit', 'kaspi', ?)", (bid, b["deposit"], db.now_iso()))
        rental.checkout(bid, car["mileage"], 100, "сызат жоқ")
        assert db.query("SELECT status FROM cars WHERE id=?", (car["id"],), one=True)["status"] == "rented"
        late = db.iso(rental.parse(e) + timedelta(hours=3))
        ch = rental.checkin(bid, car["mileage"] + 1000, 100, 0, "", returned_at=late)
        assert ch["late_hours"] == 3 and ch["over_km"] == 100
        c2 = db.query("SELECT * FROM cars WHERE id=?", (car["id"],), one=True)
        assert c2["status"] in ("available", "maintenance") and c2["branch_id"] == 2 and c2["mileage"] == car["mileage"] + 1000
        assert rental.balance(bid)["left"] == ch["total"]


def test_checkin_triggers_maintenance(app):
    car, cust, s, e = _free_car_and_customer(app)
    with app.app_context():
        bid = rental.create_booking(car["id"], cust["id"], s, e, [], 1, 1, 2)
        b = db.query("SELECT * FROM bookings WHERE id=?", (bid,), one=True)
        for kind, amt in (("rental", b["total"]), ("deposit", b["deposit"])):
            db.execute("INSERT INTO payments (booking_id, amount, kind, method, ts) VALUES (?,?,?, 'cash', ?)", (bid, amt, kind, db.now_iso()))
        rental.checkout(bid, car["mileage"], 100, "")
        rental.checkin(bid, car["next_service_km"] + 10, 100, 0, "", returned_at=e)
        assert db.query("SELECT status FROM cars WHERE id=?", (car["id"],), one=True)["status"] == "maintenance"
        assert db.query("SELECT 1 FROM maintenance WHERE car_id=? AND status='planned'", (car["id"],), one=True)


def test_online_booking(client, app):
    car, _, s, e = _free_car_and_customer(app)
    client.get(f"/book/{car['id']}?start_at={s}&end_at={e}")
    with client.session_transaction() as sess:
        token = sess["csrf"]
    with app.app_context():
        iin = rental.make_iin("95061240099")
    data = {"csrf": token, "full_name": "Тест Тестов", "iin": iin, "birth_date": "1995-06-12", "phone": "+7 700 000 00 00",
            "license_no": "AV000001", "license_issued": "2014-01-01", "license_until": "2034-01-01", "agree": "1"}
    r = client.post(f"/book/{car['id']}?start_at={s}&end_at={e}", data=dict(data, iin="123456789012"))
    assert "ЖСН қате".encode() in r.data
    r = client.post(f"/book/{car['id']}?start_at={s}&end_at={e}", data=data)
    assert r.status_code == 302 and "/book/done/" in r.location
    with app.app_context():
        assert db.query("SELECT source FROM bookings ORDER BY id DESC", one=True)["source"] == "online"


def test_rbac_and_csrf(client):
    from tests.conftest import csrf, login
    assert client.get("/").status_code == 302
    login(client, "mechanic", "mech123")
    assert client.get("/maintenance").status_code == 200
    assert client.get("/reports").status_code == 302
    assert client.get("/bookings/new").status_code == 302
    token = csrf(client)
    assert client.post("/bookings/1", data={"action": "cancel", "csrf": token}).status_code == 403
    assert client.post("/bookings/1", data={"action": "cancel"}).status_code == 400


def test_api(client, app):
    h = {"Authorization": "Bearer demo-token-manager"}
    assert client.get("/api/v1/stats").status_code == 401
    assert client.get("/api/v1/stats", headers=h).json["active_rentals"] == 5
    car, cust, s, e = _free_car_and_customer(app)
    r = client.get(f"/api/v1/cars/available?start={s}&end={e}&class=econom", headers=h)
    assert r.status_code == 200 and any(c["id"] == car["id"] for c in r.json)
    r = client.post("/api/v1/bookings", json={"car_id": car["id"], "customer_id": cust["id"], "start": s, "end": e}, headers=h)
    assert r.status_code == 201
    assert client.get(f"/api/v1/bookings/{r.json['id']}", headers=h).json["source"] == "api"
    hm = {"Authorization": "Bearer demo-token-mechanic"}
    assert client.post("/api/v1/bookings", json={}, headers=hm).status_code == 403
