"""Бизнес-ережелердің тесттері: баға, ЖСН, бос болу, клиент талаптары, қайтару төлемдері."""
from datetime import timedelta

import pytest

from app import db, rental

CAR = {"id": 0, "price_day": 20000, "car_class": "comfort"}


def test_rental_days_and_discount():
    assert rental.rental_days("2030-01-01T10:00", "2030-01-02T10:00") == 1
    assert rental.rental_days("2030-01-01T10:00", "2030-01-02T11:00") == 2        # басталған тәулік толық есептеледі
    with pytest.raises(rental.RentalError):
        rental.rental_days("2030-01-02T10:00", "2030-01-01T10:00")
    assert [rental.discount_for(d) for d in (1, 3, 7, 14, 30)] == [0, 5, 10, 15, 20]


def test_quote_with_extras():
    q = rental.quote(CAR, "2030-01-01T10:00", "2030-01-08T10:00", ["gps", "casco", "bad"])
    assert q["days"] == 7 and q["discount_pct"] == 10
    assert q["base_after"] == 126000                        # 20000·7·0.9
    assert q["extras_cost"] == (1000 + 3000) * 7 and q["extras"] == ["gps", "casco"]
    assert q["total"] == 126000 + 28000 and q["deposit"] == 80000


def test_iin_checksum():
    iin = rental.make_iin("92031530012")
    assert rental.valid_iin(iin)
    bad = iin[:-1] + str((int(iin[-1]) + 1) % 10)
    assert not rental.valid_iin(bad) and not rental.valid_iin("123") and not rental.valid_iin("abcdefghijkl")


def test_return_charges():
    b = {"end_at": "2030-01-04T10:00", "price_day": 20000, "out_mileage": 1000, "days": 3, "out_fuel": 100}
    ch = rental.return_charges(b, CAR, "2030-01-04T10:50", 1900, 100, 0)     # шегінде, кешікпеген
    assert ch["total"] == 0
    ch = rental.return_charges(b, CAR, "2030-01-04T13:30", 2100, 80, 15000)
    assert ch["late_hours"] == 4 and ch["late_fee"] == 8000                 # 4 сағ × 10% × 20000
    assert ch["over_km"] == 200 and ch["km_fee"] == 200 * 60
    assert ch["fuel_fee"] == 3000                                           # 20% × 50 л × 300 ₸
    assert ch["total"] == 8000 + 12000 + 3000 + 15000


def test_availability_overlap_and_buffer(app):
    with app.app_context():
        b = db.query("SELECT * FROM bookings WHERE status='reserved' ORDER BY start_at DESC", one=True)
        s, e = rental.parse(b["start_at"]), rental.parse(b["end_at"])
        assert not rental.is_available(b["car_id"], db.iso(s + timedelta(hours=5)), db.iso(e + timedelta(days=1)))
        assert not rental.is_available(b["car_id"], db.iso(e + timedelta(hours=1)), db.iso(e + timedelta(days=2)))   # буфер 2 сағ
        assert rental.is_available(b["car_id"], db.iso(e + timedelta(hours=3)), db.iso(e + timedelta(days=2)))
        assert not rental.is_available(13, db.iso(db.now() + timedelta(hours=2)), db.iso(db.now() + timedelta(days=1)))  # жөндеуде


def test_customer_requirements(app):
    with app.app_context():
        young = db.query("SELECT * FROM customers WHERE full_name LIKE 'Оспанов%'", one=True)     # 2003 ж.т.
        business = db.query("SELECT * FROM cars WHERE car_class='business'", one=True)
        econom = db.query("SELECT * FROM cars WHERE car_class='econom'", one=True)
        end = db.iso(db.now() + timedelta(days=3))
        assert any("жасы" in i for i in rental.check_customer(young, business, end))
        assert rental.check_customer(young, econom, end) == []
        bl = db.query("SELECT * FROM customers WHERE blacklisted=1", one=True)
        assert any("қара тізім" in i for i in rental.check_customer(bl, econom, end))
