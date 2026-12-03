"""SQLite дерекқоры: схема, қосылым, демонстрациялық деректер."""
import json
import random
import sqlite3
from datetime import datetime, timedelta

from flask import current_app, g
from werkzeug.security import generate_password_hash

SCHEMA = """
CREATE TABLE IF NOT EXISTS branches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    address TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    full_name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('admin', 'manager', 'mechanic')),
    branch_id INTEGER REFERENCES branches(id),
    api_token TEXT UNIQUE
);

CREATE TABLE IF NOT EXISTS cars (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    branch_id INTEGER NOT NULL REFERENCES branches(id),
    brand TEXT NOT NULL,
    model TEXT NOT NULL,
    year INTEGER NOT NULL,
    plate TEXT UNIQUE NOT NULL,
    vin TEXT UNIQUE NOT NULL,
    car_class TEXT NOT NULL,
    transmission TEXT NOT NULL,
    fuel TEXT NOT NULL,
    seats INTEGER NOT NULL,
    color TEXT,
    price_day REAL NOT NULL CHECK (price_day > 0),
    mileage INTEGER NOT NULL DEFAULT 0,
    next_service_km INTEGER NOT NULL,
    insurance_until TEXT NOT NULL,
    inspection_until TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'rented', 'maintenance', 'inactive'))
);

CREATE TABLE IF NOT EXISTS customers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name TEXT NOT NULL,
    iin TEXT UNIQUE NOT NULL,
    phone TEXT NOT NULL,
    email TEXT,
    birth_date TEXT NOT NULL,
    license_no TEXT NOT NULL,
    license_issued TEXT NOT NULL,
    license_until TEXT NOT NULL,
    blacklisted INTEGER NOT NULL DEFAULT 0,
    notes TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS bookings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    car_id INTEGER NOT NULL REFERENCES cars(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    start_at TEXT NOT NULL,
    end_at TEXT NOT NULL,
    pickup_branch INTEGER NOT NULL REFERENCES branches(id),
    return_branch INTEGER NOT NULL REFERENCES branches(id),
    status TEXT NOT NULL DEFAULT 'reserved'
        CHECK (status IN ('reserved', 'active', 'completed', 'cancelled', 'no_show')),
    days INTEGER NOT NULL,
    price_day REAL NOT NULL,
    discount_pct INTEGER NOT NULL DEFAULT 0,
    extras TEXT NOT NULL DEFAULT '[]',
    base_cost REAL NOT NULL,
    extras_cost REAL NOT NULL DEFAULT 0,
    total REAL NOT NULL,
    deposit REAL NOT NULL,
    out_at TEXT, out_mileage INTEGER, out_fuel INTEGER, out_notes TEXT,
    in_at TEXT, in_mileage INTEGER, in_fuel INTEGER, in_notes TEXT,
    extra_charges REAL DEFAULT 0,
    charges_json TEXT,
    source TEXT NOT NULL DEFAULT 'office' CHECK (source IN ('office', 'online', 'api')),
    created_by INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS payments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    booking_id INTEGER NOT NULL REFERENCES bookings(id),
    amount REAL NOT NULL CHECK (amount > 0),
    kind TEXT NOT NULL CHECK (kind IN ('rental', 'deposit', 'deposit_refund', 'penalty')),
    method TEXT NOT NULL CHECK (method IN ('cash', 'card', 'kaspi')),
    ts TEXT NOT NULL,
    user_id INTEGER REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS maintenance (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    car_id INTEGER NOT NULL REFERENCES cars(id),
    kind TEXT NOT NULL,
    description TEXT,
    cost REAL NOT NULL DEFAULT 0,
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    mileage INTEGER,
    status TEXT NOT NULL DEFAULT 'planned' CHECK (status IN ('planned', 'in_progress', 'done'))
);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    details TEXT
);
"""


def now() -> datetime:
    return datetime.now().replace(second=0, microsecond=0)


def iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M")


def now_iso() -> str:
    return iso(now())


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_exc=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def init_app(app):
    app.teardown_appcontext(close_db)


def query(sql, args=(), one=False):
    rows = get_db().execute(sql, args).fetchall()
    return (rows[0] if rows else None) if one else rows


def execute(sql, args=()):
    conn = get_db()
    cur = conn.execute(sql, args)
    conn.commit()
    return cur.lastrowid


def audit(actor: str, action: str, details: str = ""):
    execute("INSERT INTO audit_log (ts, actor, action, details) VALUES (?, ?, ?, ?)", (now_iso(), actor, action, details))


def ensure_schema():
    conn = get_db()
    conn.executescript(SCHEMA)
    conn.commit()
    if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        seed_demo_data()


# ------------------------------------------------------------------ демо-деректер

CARS = [  # brand, model, year, class, transmission, fuel, seats, color, price
    ("Hyundai", "Accent", 2023, "econom", "Автомат", "Бензин", 5, "Ақ", 15000),
    ("Kia", "Rio", 2023, "econom", "Автомат", "Бензин", 5, "Сұр", 15000),
    ("Chevrolet", "Cobalt", 2024, "econom", "Механика", "Бензин", 5, "Ақ", 12000),
    ("Lada", "Vesta", 2024, "econom", "Механика", "Бензин", 5, "Көк", 11000),
    ("Toyota", "Corolla", 2023, "comfort", "Автомат", "Бензин", 5, "Қара", 22000),
    ("Hyundai", "Elantra", 2024, "comfort", "Автомат", "Бензин", 5, "Ақ", 22000),
    ("Kia", "K5", 2023, "comfort", "Автомат", "Бензин", 5, "Сұр", 26000),
    ("Toyota", "Camry 75", 2024, "business", "Автомат", "Бензин", 5, "Қара", 35000),
    ("Hyundai", "Sonata", 2024, "business", "Автомат", "Бензин", 5, "Қара", 33000),
    ("Mercedes-Benz", "E 200", 2022, "business", "Автомат", "Бензин", 5, "Қара", 60000),
    ("Toyota", "RAV4", 2023, "suv", "Автомат", "Бензин", 5, "Ақ", 38000),
    ("Hyundai", "Tucson", 2024, "suv", "Автомат", "Бензин", 5, "Сұр", 32000),
    ("Chery", "Tiggo 7 Pro", 2024, "suv", "Автомат", "Бензин", 5, "Қызыл", 27000),
    ("Toyota", "Land Cruiser Prado", 2022, "suv", "Автомат", "Дизель", 7, "Қара", 65000),
    ("Hyundai", "Staria", 2023, "minivan", "Автомат", "Дизель", 9, "Ақ", 45000),
    ("Kia", "Carnival", 2023, "minivan", "Автомат", "Дизель", 8, "Сұр", 48000),
]

CUSTOMERS = [  # name, birth year, license issued year
    ("Нұрланов Арман Серікұлы", 1992, 2012), ("Сейітова Айгерім Болатқызы", 1995, 2015),
    ("Ким Виктор Алексеевич", 1988, 2007), ("Жұмабаев Ерлан Маратұлы", 1985, 2004),
    ("Әбдірахман Дана Ержанқызы", 1999, 2019), ("Петров Сергей Иванович", 1979, 1999),
    ("Тоқтарова Мадина Асқарқызы", 1997, 2017), ("Оспанов Бауыржан Қайратұлы", 2003, 2022),
    ("Ахметова Жанар Нұрланқызы", 1990, 2010), ("Ли Елена Сергеевна", 1994, 2016),
    ("Сәрсенбаев Нұрсұлтан Ғалымұлы", 2001, 2020), ("Құдайбергенов Азамат Ерболұлы", 1987, 2006),
    ("Иванова Ольга Петровна", 1983, 2003), ("Мұхтаров Дәулет Әділұлы", 1996, 2018),
]


def seed_demo_data():
    from . import rental
    rnd = random.Random(7)
    conn = get_db()
    t0 = now()
    conn.execute("INSERT INTO branches (name, address) VALUES ('Орталық кеңсе', 'Алматы қ., Абай даңғылы, 150')")
    conn.execute("INSERT INTO branches (name, address) VALUES ('Әуежай', 'Алматы халықаралық әуежайы, Майлин к., 2')")
    for u, n, pw, role, br in [("admin", "Жүйе әкімшісі", "admin123", "admin", 1),
                               ("manager", "Менеджер Е. Қасымов", "man123", "manager", 1),
                               ("airport", "Менеджер А. Серікова", "man123", "manager", 2),
                               ("mechanic", "Механик Б. Әлиев", "mech123", "mechanic", 1)]:
        conn.execute("INSERT INTO users (username, full_name, password_hash, role, branch_id, api_token) VALUES (?,?,?,?,?,?)",
                     (u, n, generate_password_hash(pw), role, br, f"demo-token-{u}"))
    regions = ["02", "02", "02", "05"]
    letters = ["ABC", "AKM", "BTA", "DDA", "EKO", "KAZ", "MTR", "NUR", "RTA", "SAK", "TAU", "ZHA", "ALM", "OKS", "PRK", "BIR"]
    for i, (br, mo, yr, cls, tr, fu, seats, color, price) in enumerate(CARS):
        mileage = rnd.randint(8000, 85000)
        conn.execute(
            "INSERT INTO cars (branch_id, brand, model, year, plate, vin, car_class, transmission, fuel, seats, color, price_day, "
            "mileage, next_service_km, insurance_until, inspection_until, status) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?, 'available')",
            (1 if i % 3 else 2, br, mo, yr, f"{100 + i * 37 % 900:03d}{letters[i]}{regions[i % 4]}", f"DEMOVIN{yr}{i:010d}",
             cls, tr, fu, seats, color, price, mileage, (mileage // 10000 + 1) * 10000,
             (t0.date() + timedelta(days=rnd.randint(20, 300))).isoformat(),
             (t0.date() + timedelta(days=rnd.randint(30, 360))).isoformat()))
    # ескертулер үшін бір көліктің сақтандыруы жақында бітеді, біреуінің ТО-сы жақын
    conn.execute("UPDATE cars SET insurance_until=? WHERE id=6", ((t0.date() + timedelta(days=9)).isoformat(),))
    conn.execute("UPDATE cars SET mileage=next_service_km-300 WHERE id=3")
    for i, (name, by, ly) in enumerate(CUSTOMERS):
        bd = f"{by}-{rnd.randint(1, 12):02d}-{rnd.randint(1, 28):02d}"
        female = "қызы" in name or name.split()[-1].endswith("вна")
        g_digit = (4 if female else 3) if by < 2000 else (6 if female else 5)
        iin = rental.make_iin(f"{str(by)[2:]}{bd[5:7]}{bd[8:10]}{g_digit}{i:04d}") \
            or rental.make_iin(f"{str(by)[2:]}{bd[5:7]}{bd[8:10]}{g_digit}{i + 50:04d}")
        conn.execute(
            "INSERT INTO customers (full_name, iin, phone, email, birth_date, license_no, license_issued, license_until, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (name, iin, f"+7 70{rnd.randint(0, 8)} {rnd.randint(100, 999)} {rnd.randint(10, 99)} {rnd.randint(10, 99)}",
             f"client{i + 1}@mail.kz", bd, f"AV{rnd.randint(100000, 999999)}", f"{ly}-{rnd.randint(1, 12):02d}-10",
             f"{ly + 10 if ly + 10 > t0.year else t0.year + 3}-{rnd.randint(1, 12):02d}-10", iso(t0 - timedelta(days=200))))
    conn.execute("UPDATE customers SET blacklisted=1, notes='Көлікті зақымдап, өтемақы төлемеген' WHERE id=6")
    conn.commit()

    cars = conn.execute("SELECT * FROM cars").fetchall()
    good_customers = [c["id"] for c in conn.execute("SELECT * FROM customers WHERE blacklisted=0 AND id NOT IN (8)").fetchall()]

    def add_booking(car, cust_id, start, days, status, extras):
        end = start + timedelta(days=days)
        q = rental.quote(car, iso(start), iso(end), extras)
        cur = conn.execute(
            "INSERT INTO bookings (car_id, customer_id, start_at, end_at, pickup_branch, return_branch, status, days, price_day, "
            "discount_pct, extras, base_cost, extras_cost, total, deposit, source, created_by, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (car["id"], cust_id, iso(start), iso(end), car["branch_id"], car["branch_id"], status, q["days"], q["price_day"],
             q["discount_pct"], json.dumps(q["extras"]), q["base_after"], q["extras_cost"], q["total"], q["deposit"],
             rnd.choice(["office", "office", "online"]), 2, iso(start - timedelta(days=rnd.randint(1, 10)))))
        return cur.lastrowid, q, end

    # 6 айлық тарих
    for car in cars:
        t = t0 - timedelta(days=180) + timedelta(days=rnd.randint(0, 10))
        while t < t0 - timedelta(days=14):
            days = rnd.choice([1, 2, 3, 3, 4, 5, 7, 7, 10, 14])
            start = t.replace(hour=rnd.choice([9, 10, 12, 15, 18]), minute=0)
            extras = rnd.sample(list(rental.EXTRAS), rnd.choice([0, 0, 1, 1, 2]))
            bid, q, end = add_booking(car, rnd.choice(good_customers), start, days, "completed", extras)
            out_m = rnd.randint(5000, 80000)
            driven = rnd.randint(60, 320) * days
            late = rnd.random() < 0.12
            in_at = end + timedelta(hours=rnd.randint(2, 6)) if late else end - timedelta(minutes=rnd.randint(0, 90))
            out_fuel, in_fuel = 100, rnd.choice([100, 100, 90, 75])
            ch = rental.return_charges({"end_at": iso(end), "price_day": q["price_day"], "out_mileage": out_m, "days": q["days"],
                                        "out_fuel": out_fuel}, car, iso(in_at), out_m + driven, in_fuel, 0)
            conn.execute("UPDATE bookings SET out_at=?, out_mileage=?, out_fuel=?, in_at=?, in_mileage=?, in_fuel=?, extra_charges=?, "
                         "charges_json=? WHERE id=?", (iso(start), out_m, out_fuel, iso(in_at), out_m + driven, in_fuel,
                                                       ch["total"], json.dumps(ch), bid))
            method = rnd.choice(["kaspi", "kaspi", "card", "cash"])
            conn.execute("INSERT INTO payments (booking_id, amount, kind, method, ts, user_id) VALUES (?,?, 'rental', ?, ?, 2)",
                         (bid, q["total"], method, iso(start)))
            conn.execute("INSERT INTO payments (booking_id, amount, kind, method, ts, user_id) VALUES (?,?, 'deposit', ?, ?, 2)",
                         (bid, q["deposit"], method, iso(start)))
            if ch["total"]:
                conn.execute("INSERT INTO payments (booking_id, amount, kind, method, ts, user_id) VALUES (?,?, 'penalty', ?, ?, 2)",
                             (bid, ch["total"], method, iso(in_at)))
            conn.execute("INSERT INTO payments (booking_id, amount, kind, method, ts, user_id) VALUES (?,?, 'deposit_refund', ?, ?, 2)",
                         (bid, q["deposit"], method, iso(in_at)))
            t = end + timedelta(days=rnd.randint(1, 9))
    # Ағымдағы жағдай
    for car_id, cust_idx, offset_days, days in [(1, 0, -2, 5), (5, 1, -1, 3), (8, 2, -3, 7), (11, 3, -1, 2), (15, 8, -4, 6)]:
        car = conn.execute("SELECT * FROM cars WHERE id=?", (car_id,)).fetchone()
        start = (t0 + timedelta(days=offset_days)).replace(hour=10, minute=0)
        bid, q, end = add_booking(car, good_customers[cust_idx], start, days, "active", ["gps"] if car_id == 8 else [])
        conn.execute("UPDATE bookings SET out_at=?, out_mileage=?, out_fuel=100 WHERE id=?", (iso(start), car["mileage"], bid))
        conn.execute("UPDATE cars SET status='rented' WHERE id=?", (car_id,))
        for kind, amt in (("rental", q["total"]), ("deposit", q["deposit"])):
            conn.execute("INSERT INTO payments (booking_id, amount, kind, method, ts, user_id) VALUES (?,?,?, 'kaspi', ?, 2)",
                         (bid, amt, kind, iso(start)))
    # бір жалдау кешігуде
    conn.execute("UPDATE bookings SET end_at=? WHERE car_id=11 AND status='active'", (iso(t0 - timedelta(hours=3)),))
    for car_id, cust_idx, offset_days, days, extras in [(2, 4, 1, 3, ["child_seat"]), (7, 6, 2, 4, []), (12, 9, 0, 2, ["casco"]),
                                                         (16, 10, 3, 5, ["driver2"]), (9, 11, 5, 10, [])]:
        car = conn.execute("SELECT * FROM cars WHERE id=?", (car_id,)).fetchone()
        start = (t0 + timedelta(days=offset_days)).replace(hour=12, minute=0)
        if offset_days == 0:
            start = t0 + timedelta(hours=3)
        add_booking(car, good_customers[cust_idx], start, days, "reserved", extras)
    conn.execute("UPDATE cars SET status='maintenance' WHERE id=13")
    conn.execute("INSERT INTO maintenance (car_id, kind, description, cost, start_date, end_date, mileage, status) "
                 "VALUES (13, 'Жөндеу', 'Алдыңғы бампер мен фараны ауыстыру', 185000, ?, ?, ?, 'in_progress')",
                 ((t0.date() - timedelta(days=1)).isoformat(), (t0.date() + timedelta(days=2)).isoformat(),
                  conn.execute("SELECT mileage FROM cars WHERE id=13").fetchone()[0]))
    for cid in (4, 10, 14):
        d = t0.date() - timedelta(days=rnd.randint(10, 150))
        conn.execute("INSERT INTO maintenance (car_id, kind, description, cost, start_date, end_date, mileage, status) "
                     "VALUES (?, 'ТО', 'Май, сүзгілер, тежегіш колодкалары', ?, ?, ?, NULL, 'done')",
                     (cid, rnd.randint(35000, 90000), d.isoformat(), (d + timedelta(days=1)).isoformat()))
    conn.commit()
    audit("system", "seed", "Демонстрациялық деректер жүктелді")
