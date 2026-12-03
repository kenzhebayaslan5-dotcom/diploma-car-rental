"""Автопрокаттың бизнес-ережелері: бос көлікті тексеру, клиенттің талаптарға
сәйкестігі, бағаны есептеу, көлікті қайтарудағы қосымша төлемдер."""
import json
import math
from datetime import date, datetime, timedelta

from . import db

CAR_CLASSES = {
    "econom": {"name": "Эконом", "deposit": 50000, "min_age": 21, "min_exp": 2, "km_limit": 300, "km_fee": 40},
    "comfort": {"name": "Комфорт", "deposit": 80000, "min_age": 21, "min_exp": 2, "km_limit": 300, "km_fee": 60},
    "business": {"name": "Бизнес", "deposit": 150000, "min_age": 25, "min_exp": 3, "km_limit": 250, "km_fee": 100},
    "suv": {"name": "Кроссовер / SUV", "deposit": 120000, "min_age": 23, "min_exp": 3, "km_limit": 300, "km_fee": 80},
    "minivan": {"name": "Минивэн", "deposit": 100000, "min_age": 23, "min_exp": 3, "km_limit": 300, "km_fee": 70},
}

EXTRAS = {
    "child_seat": ("Балалар орындығы", 1500),
    "gps": ("GPS-навигатор", 1000),
    "driver2": ("Қосымша жүргізуші", 2000),
    "casco": ("Толық сақтандыру (КАСКО)", 3000),
}

# Ұзақ мерзімге жеңілдік: (ең аз тәулік, жеңілдік %)
DISCOUNTS = [(30, 20), (14, 15), (7, 10), (3, 5)]

BUFFER_HOURS = 2          # көліктерді жуу/дайындау уақыты
LATE_GRACE_MIN = 60       # кешігуге рұқсат етілген уақыт
TANK_L, FUEL_PRICE = 50, 300

BOOKING_STATUS = {"reserved": "Броньдалған", "active": "Жалға берілді", "completed": "Аяқталды",
                  "cancelled": "Бас тартылды", "no_show": "Келмеді"}
CAR_STATUS = {"available": "Бос", "rented": "Жалда", "maintenance": "Қызмет көрсетуде", "inactive": "Пайдаланылмайды"}


class RentalError(Exception):
    pass


def parse(dt: str) -> datetime:
    return datetime.fromisoformat(dt)


def rental_days(start: str, end: str) -> int:
    hours = (parse(end) - parse(start)).total_seconds() / 3600
    if hours <= 0:
        raise RentalError("Қайтару уақыты алу уақытынан кейін болуы керек")
    return max(1, math.ceil(hours / 24 - 1e-9))


def discount_for(days: int) -> int:
    for min_days, pct in DISCOUNTS:
        if days >= min_days:
            return pct
    return 0


def quote(car, start: str, end: str, extras: list[str]) -> dict:
    """Жалға алу құнын есептеу."""
    days = rental_days(start, end)
    pct = discount_for(days)
    base = car["price_day"] * days
    base_after = round(base * (100 - pct) / 100)
    extras = [e for e in extras if e in EXTRAS]
    extras_cost = sum(EXTRAS[e][1] for e in extras) * days
    deposit = CAR_CLASSES[car["car_class"]]["deposit"]
    return {"days": days, "price_day": car["price_day"], "discount_pct": pct, "base": base,
            "base_after": base_after, "extras": extras, "extras_cost": extras_cost,
            "total": base_after + extras_cost, "deposit": deposit}


def is_available(car_id: int, start: str, end: str, exclude_booking: int | None = None) -> bool:
    car = db.query("SELECT status FROM cars WHERE id=?", (car_id,), one=True)
    if car is None or car["status"] in ("maintenance", "inactive"):
        return False
    s = db.iso(parse(start) - timedelta(hours=BUFFER_HOURS))
    e = db.iso(parse(end) + timedelta(hours=BUFFER_HOURS))
    clash = db.query(
        "SELECT 1 FROM bookings WHERE car_id=? AND status IN ('reserved','active') AND id<>? "
        "AND start_at < ? AND end_at > ?", (car_id, exclude_booking or 0, e, s), one=True)
    if clash:
        return False
    mnt = db.query("SELECT 1 FROM maintenance WHERE car_id=? AND status<>'done' AND start_date < ? AND end_date >= ?",
                   (car_id, end[:10], start[:10]), one=True)
    return mnt is None


def available_cars(start: str, end: str, car_class: str = "", branch_id: int | None = None):
    sql, args = "SELECT c.*, b.name AS branch FROM cars c JOIN branches b ON b.id=c.branch_id WHERE c.status NOT IN ('inactive')", []
    if car_class in CAR_CLASSES:
        sql += " AND c.car_class=?"; args.append(car_class)
    if branch_id:
        sql += " AND c.branch_id=?"; args.append(branch_id)
    return [c for c in db.query(sql + " ORDER BY c.price_day", args) if is_available(c["id"], start, end)]


def years_between(d1: date, d2: date) -> float:
    return (d2 - d1).days / 365.25


def check_customer(customer, car, end: str) -> list[str]:
    """Клиенттің жас, жүргізу өтілі, куәлік мерзімі және қара тізім бойынша талаптарға сәйкестігі."""
    cls = CAR_CLASSES[car["car_class"]]
    issues = []
    today = db.now().date()
    if customer["blacklisted"]:
        issues.append("Клиент қара тізімде")
    age = years_between(date.fromisoformat(customer["birth_date"]), today)
    if age < cls["min_age"]:
        issues.append(f"{cls['name']} класы үшін жасы кемінде {cls['min_age']} болуы керек (қазір {int(age)})")
    exp = years_between(date.fromisoformat(customer["license_issued"]), today)
    if exp < cls["min_exp"]:
        issues.append(f"Жүргізу өтілі кемінде {cls['min_exp']} жыл болуы керек (қазір {exp:.1f})")
    if date.fromisoformat(customer["license_until"]) < parse(end).date():
        issues.append("Жүргізуші куәлігінің мерзімі жалға алу аяқталғанша бітеді")
    return issues


def valid_iin(iin: str) -> bool:
    """ЖСН (ИИН) бақылау цифрын тексеру."""
    if len(iin) != 12 or not iin.isdigit():
        return False
    d = [int(c) for c in iin]
    s = sum(d[i] * (i + 1) for i in range(11)) % 11
    if s == 10:
        w2 = [3, 4, 5, 6, 7, 8, 9, 10, 11, 1, 2]
        s = sum(d[i] * w2[i] for i in range(11)) % 11
        if s == 10:
            return False
    return s == d[11]


def make_iin(first11: str) -> str | None:
    """11 цифрға бақылау цифрын қосу (демо-деректер үшін)."""
    for c in "0123456789":
        if valid_iin(first11 + c):
            return first11 + c
    return None


def create_booking(car_id: int, customer_id: int, start: str, end: str, extras: list[str],
                   pickup_branch: int, return_branch: int, user_id: int | None, source: str = "office") -> int:
    car = db.query("SELECT * FROM cars WHERE id=?", (car_id,), one=True)
    cust = db.query("SELECT * FROM customers WHERE id=?", (customer_id,), one=True)
    if car is None or cust is None:
        raise RentalError("Көлік немесе клиент табылмады")
    if parse(start) < db.now() - timedelta(minutes=30):
        raise RentalError("Өткен уақытқа брондауға болмайды")
    q = quote(car, start, end, extras)
    issues = check_customer(cust, car, end)
    if issues:
        raise RentalError("; ".join(issues))
    if not is_available(car_id, start, end):
        raise RentalError("Көлік бұл уақытта бос емес")
    bid = db.execute(
        "INSERT INTO bookings (car_id, customer_id, start_at, end_at, pickup_branch, return_branch, status, days, price_day, "
        "discount_pct, extras, base_cost, extras_cost, total, deposit, source, created_by, created_at) "
        "VALUES (?,?,?,?,?,?, 'reserved', ?,?,?,?,?,?,?,?,?,?,?)",
        (car_id, customer_id, start, end, pickup_branch, return_branch, q["days"], q["price_day"], q["discount_pct"],
         json.dumps(q["extras"]), q["base_after"], q["extras_cost"], q["total"], q["deposit"], source, user_id, db.now_iso()))
    return bid


def checkout(booking_id: int, mileage: int, fuel_pct: int, notes: str):
    b = db.query("SELECT * FROM bookings WHERE id=?", (booking_id,), one=True)
    if b is None or b["status"] != "reserved":
        raise RentalError("Тек броньдалған жалдауды беруге болады")
    car = db.query("SELECT * FROM cars WHERE id=?", (b["car_id"],), one=True)
    if mileage < car["mileage"]:
        raise RentalError(f"Жүріс көліктегі соңғы мәннен ({car['mileage']} км) кем болмауы керек")
    if not 0 <= fuel_pct <= 100:
        raise RentalError("Жанармай деңгейі 0–100%")
    paid = db.query("SELECT COALESCE(SUM(amount),0) s FROM payments WHERE booking_id=? AND kind IN ('rental','deposit')",
                    (booking_id,), one=True)["s"]
    if paid < b["total"] + b["deposit"]:
        raise RentalError(f"Төлем толық емес: {paid:,.0f} / {b['total'] + b['deposit']:,.0f} ₸ (жалдау + кепіл)")
    db.execute("UPDATE bookings SET status='active', out_at=?, out_mileage=?, out_fuel=?, out_notes=? WHERE id=?",
               (db.now_iso(), mileage, fuel_pct, notes, booking_id))
    db.execute("UPDATE cars SET status='rented', mileage=? WHERE id=?", (mileage, b["car_id"]))


def return_charges(b, car, returned_at: str, mileage: int, fuel_pct: int, damage_cost: float) -> dict:
    """Көлікті қайтарудағы қосымша төлемдер: кешігу, жүріс лимиті, жанармай, зақым."""
    cls = CAR_CLASSES[car["car_class"]]
    late_min = (parse(returned_at) - parse(b["end_at"])).total_seconds() / 60
    late_fee, late_hours = 0, 0
    if late_min > LATE_GRACE_MIN:
        late_hours = math.ceil(late_min / 60)
        full_days, rem_hours = divmod(late_hours, 24)
        late_fee = full_days * b["price_day"] + min(b["price_day"], rem_hours * 0.1 * b["price_day"])
    driven = mileage - b["out_mileage"]
    if driven < 0:
        raise RentalError("Қайтарудағы жүріс берудегі мәннен кем")
    limit = cls["km_limit"] * b["days"]
    over_km = max(0, driven - limit)
    km_fee = over_km * cls["km_fee"]
    fuel_fee = max(0, b["out_fuel"] - fuel_pct) / 100 * TANK_L * FUEL_PRICE
    damage_cost = max(0.0, float(damage_cost or 0))
    total = round(late_fee + km_fee + fuel_fee + damage_cost)
    return {"late_hours": late_hours, "late_fee": round(late_fee), "driven": driven, "limit": limit, "over_km": over_km,
            "km_fee": round(km_fee), "fuel_fee": round(fuel_fee), "damage": round(damage_cost), "total": total}


def checkin(booking_id: int, mileage: int, fuel_pct: int, damage_cost: float, notes: str, returned_at: str | None = None) -> dict:
    b = db.query("SELECT * FROM bookings WHERE id=?", (booking_id,), one=True)
    if b is None or b["status"] != "active":
        raise RentalError("Тек белсенді жалдауды қабылдауға болады")
    car = db.query("SELECT * FROM cars WHERE id=?", (b["car_id"],), one=True)
    returned_at = returned_at or db.now_iso()
    ch = return_charges(b, car, returned_at, mileage, fuel_pct, damage_cost)
    db.execute("UPDATE bookings SET status='completed', in_at=?, in_mileage=?, in_fuel=?, in_notes=?, extra_charges=?, "
               "charges_json=? WHERE id=?", (returned_at, mileage, fuel_pct, notes, ch["total"], json.dumps(ch), booking_id))
    new_status = "maintenance" if mileage >= car["next_service_km"] else "available"
    db.execute("UPDATE cars SET status=?, mileage=?, branch_id=? WHERE id=?",
               (new_status, mileage, b["return_branch"], b["car_id"]))
    if new_status == "maintenance":
        db.execute("INSERT INTO maintenance (car_id, kind, description, cost, start_date, end_date, mileage, status) "
                   "VALUES (?, 'ТО', 'Жүріс бойынша жоспарлы техникалық қызмет көрсету', 0, ?, ?, ?, 'planned')",
                   (b["car_id"], db.now().date().isoformat(), (db.now().date() + timedelta(days=1)).isoformat(), mileage))
    return ch


def balance(booking_id: int) -> dict:
    b = db.query("SELECT * FROM bookings WHERE id=?", (booking_id,), one=True)
    rows = {r["kind"]: r["s"] for r in db.query(
        "SELECT kind, SUM(amount) s FROM payments WHERE booking_id=? GROUP BY kind", (booking_id,))}
    due = b["total"] + (b["extra_charges"] or 0)
    paid = rows.get("rental", 0) + rows.get("penalty", 0)
    deposit_held = rows.get("deposit", 0) - rows.get("deposit_refund", 0)
    return {"due": due, "paid": paid, "left": round(due - paid), "deposit_held": deposit_held, "deposit": b["deposit"]}


def alerts():
    """Техникалық қызмет көрсету, сақтандыру және техникалық байқау мерзімдері туралы ескертулер."""
    out = []
    soon = (db.now().date() + timedelta(days=14)).isoformat()
    for c in db.query("SELECT * FROM cars WHERE status<>'inactive'"):
        name = f"{c['brand']} {c['model']} ({c['plate']})"
        if c["mileage"] >= c["next_service_km"] - 500:
            out.append(("warn", name, f"ТО жақын: {c['mileage']:,} / {c['next_service_km']:,} км".replace(",", " ")))
        if c["insurance_until"] <= soon:
            out.append(("err", name, f"Сақтандыру мерзімі: {c['insurance_until']}"))
        if c["inspection_until"] <= soon:
            out.append(("err", name, f"Техникалық байқау мерзімі: {c['inspection_until']}"))
    for b in db.query("SELECT b.*, c.plate FROM bookings b JOIN cars c ON c.id=b.car_id "
                      "WHERE b.status='active' AND b.end_at < ?", (db.now_iso(),)):
        out.append(("err", b["plate"], f"Жалдау №{b['id']} кешігуде (қайтару {b['end_at'].replace('T', ' ')})"))
    return out
