"""Қызметкерлерге арналған веб-интерфейс."""
import json
from datetime import date, timedelta

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from . import db, rental
from .auth import login_required, roles_required

bp = Blueprint("views", __name__)
STAFF = ("admin", "manager")


def who():
    return g.user["username"]


def default_period():
    s = (db.now() + timedelta(hours=1)).replace(minute=0)
    return db.iso(s), db.iso(s + timedelta(days=3))


# ------------------------------------------------------------------ бақылау тақтасы

@bp.route("/")
@login_required
def dashboard():
    today = db.now().date().isoformat()
    month = today[:7]
    cars_total = db.query("SELECT COUNT(*) c FROM cars WHERE status<>'inactive'", one=True)["c"]
    by_status = {r["status"]: r["c"] for r in db.query("SELECT status, COUNT(*) c FROM cars GROUP BY status")}
    revenue_month = db.query("SELECT COALESCE(SUM(amount),0) s FROM payments WHERE kind IN ('rental','penalty') AND ts LIKE ?",
                             (month + "%",), one=True)["s"]
    pickups = db.query("SELECT b.*, c.brand, c.model, c.plate, cu.full_name FROM bookings b JOIN cars c ON c.id=b.car_id "
                       "JOIN customers cu ON cu.id=b.customer_id WHERE b.status='reserved' AND substr(b.start_at,1,10) <= ? "
                       "ORDER BY b.start_at", ((db.now().date() + timedelta(days=1)).isoformat(),))
    returns = db.query("SELECT b.*, c.brand, c.model, c.plate, cu.full_name FROM bookings b JOIN cars c ON c.id=b.car_id "
                       "JOIN customers cu ON cu.id=b.customer_id WHERE b.status='active' AND substr(b.end_at,1,10) <= ? "
                       "ORDER BY b.end_at", ((db.now().date() + timedelta(days=1)).isoformat(),))
    months = db.query("SELECT substr(ts,1,7) m, SUM(amount) s FROM payments WHERE kind IN ('rental','penalty') "
                      "GROUP BY m ORDER BY m DESC LIMIT 6")[::-1]
    by_class = db.query("SELECT c.car_class k, SUM(b.total + COALESCE(b.extra_charges,0)) s FROM bookings b JOIN cars c ON c.id=b.car_id "
                        "WHERE b.status='completed' GROUP BY c.car_class ORDER BY s DESC")
    util = round(100 * by_status.get("rented", 0) / cars_total) if cars_total else 0
    return render_template("dashboard.html", cars_total=cars_total, by_status=by_status, revenue_month=revenue_month,
                           pickups=pickups, returns=returns, months=months, by_class=by_class, util=util,
                           alerts=rental.alerts())


# ------------------------------------------------------------------ көліктер

@bp.route("/cars", methods=["GET", "POST"])
@login_required
def cars():
    if request.method == "POST":
        if g.user["role"] != "admin":
            abort(403)
        f = request.form
        try:
            if f["car_class"] not in rental.CAR_CLASSES:
                raise ValueError("класс")
            db.execute(
                "INSERT INTO cars (branch_id, brand, model, year, plate, vin, car_class, transmission, fuel, seats, color, price_day, "
                "mileage, next_service_km, insurance_until, inspection_until) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (int(f["branch_id"]), f["brand"].strip(), f["model"].strip(), int(f["year"]), f["plate"].strip().upper(),
                 f["vin"].strip().upper(), f["car_class"], f["transmission"], f["fuel"], int(f["seats"]), f.get("color", ""),
                 float(f["price_day"]), int(f["mileage"]), int(f["next_service_km"]), f["insurance_until"], f["inspection_until"]))
            db.audit(who(), "car.add", f["plate"])
            flash("Көлік қосылды", "ok")
        except Exception as exc:  # noqa: BLE001
            flash(f"Қате: {exc}", "error")
        return redirect(url_for("views.cars"))
    cls, st = request.args.get("class", ""), request.args.get("status", "")
    sql, args = "SELECT c.*, b.name branch FROM cars c JOIN branches b ON b.id=c.branch_id WHERE 1=1", []
    if cls in rental.CAR_CLASSES:
        sql += " AND c.car_class=?"; args.append(cls)
    if st in rental.CAR_STATUS:
        sql += " AND c.status=?"; args.append(st)
    return render_template("cars.html", cars=db.query(sql + " ORDER BY c.car_class, c.price_day", args),
                           branches=db.query("SELECT * FROM branches"), f=request.args)


@bp.route("/cars/<int:car_id>", methods=["GET", "POST"])
@login_required
def car_detail(car_id):
    c = db.query("SELECT c.*, b.name branch FROM cars c JOIN branches b ON b.id=c.branch_id WHERE c.id=?", (car_id,), one=True) or abort(404)
    if request.method == "POST":
        if g.user["role"] not in STAFF:
            abort(403)
        f = request.form
        try:
            price = float(f["price_day"])
            if price <= 0:
                raise ValueError
            status = f["status"] if f["status"] in ("available", "inactive", "maintenance") else c["status"]
            if c["status"] == "rented" and status != "rented":
                raise ValueError("Жалдағы көліктің күйін қолмен өзгертуге болмайды")
            db.execute("UPDATE cars SET price_day=?, status=?, insurance_until=?, inspection_until=?, next_service_km=? WHERE id=?",
                       (price, status if c["status"] != "rented" else "rented", f["insurance_until"], f["inspection_until"],
                        int(f["next_service_km"]), car_id))
            db.audit(who(), "car.update", f"{c['plate']}: {price} ₸/тәул., {status}")
            flash("Сақталды", "ok")
        except ValueError as exc:
            flash(f"Қате: {exc or 'мәндер дұрыс емес'}", "error")
        return redirect(url_for("views.car_detail", car_id=car_id))
    hist = db.query("SELECT b.*, cu.full_name FROM bookings b JOIN customers cu ON cu.id=b.customer_id WHERE b.car_id=? "
                    "ORDER BY b.start_at DESC LIMIT 15", (car_id,))
    mnt = db.query("SELECT * FROM maintenance WHERE car_id=? ORDER BY start_date DESC", (car_id,))
    stats = db.query("SELECT COUNT(*) n, COALESCE(SUM(total + COALESCE(extra_charges,0)),0) rev, COALESCE(SUM(days),0) d "
                     "FROM bookings WHERE car_id=? AND status='completed'", (car_id,), one=True)
    return render_template("car_detail.html", c=c, hist=hist, mnt=mnt, stats=stats)


# ------------------------------------------------------------------ күнтізбе

@bp.route("/calendar")
@login_required
def calendar():
    start = db.now().date() - timedelta(days=2)
    days = [start + timedelta(days=i) for i in range(16)]
    cars_rows = db.query("SELECT * FROM cars WHERE status<>'inactive' ORDER BY car_class, brand")
    s_iso, e_iso = start.isoformat(), (days[-1] + timedelta(days=1)).isoformat()
    bars = []
    for c in cars_rows:
        items = []
        for b in db.query("SELECT b.*, cu.full_name FROM bookings b JOIN customers cu ON cu.id=b.customer_id WHERE b.car_id=? "
                          "AND b.status IN ('reserved','active','completed') AND b.end_at > ? AND b.start_at < ?", (c["id"], s_iso, e_iso)):
            bs = max(rental.parse(b["start_at"]), rental.parse(s_iso + "T00:00"))
            be = min(rental.parse(b["end_at"]), rental.parse(e_iso + "T00:00"))
            left = (bs - rental.parse(s_iso + "T00:00")).total_seconds() / 86400 / 16 * 100
            width = max(1.5, (be - bs).total_seconds() / 86400 / 16 * 100)
            items.append({"b": b, "left": round(left, 2), "width": round(width, 2), "kind": b["status"]})
        for m in db.query("SELECT * FROM maintenance WHERE car_id=? AND status<>'done' AND end_date >= ? AND start_date < ?",
                          (c["id"], s_iso, e_iso)):
            ms = max(date.fromisoformat(m["start_date"]), start)
            me = min(date.fromisoformat(m["end_date"]) + timedelta(days=1), days[-1] + timedelta(days=1))
            items.append({"b": None, "m": m, "left": round((ms - start).days / 16 * 100, 2),
                          "width": round((me - ms).days / 16 * 100, 2), "kind": "maintenance"})
        bars.append({"c": c, "segs": items})
    now_left = round((db.now() - rental.parse(s_iso + "T00:00")).total_seconds() / 86400 / 16 * 100, 2)
    return render_template("calendar.html", days=days, bars=bars, now_left=now_left)


# ------------------------------------------------------------------ брондау

@bp.route("/bookings")
@login_required
def bookings():
    st = request.args.get("status", "")
    sql = ("SELECT b.*, c.brand, c.model, c.plate, cu.full_name FROM bookings b JOIN cars c ON c.id=b.car_id "
           "JOIN customers cu ON cu.id=b.customer_id")
    args = []
    if st in rental.BOOKING_STATUS:
        sql += " WHERE b.status=?"; args.append(st)
    rows = db.query(sql + " ORDER BY CASE b.status WHEN 'active' THEN 0 WHEN 'reserved' THEN 1 ELSE 2 END, b.start_at DESC LIMIT 150", args)
    return render_template("bookings.html", rows=rows, f=request.args)


@bp.route("/bookings/new", methods=["GET", "POST"])
@roles_required(*STAFF)
def booking_new():
    start, end = default_period()
    start = request.values.get("start_at", start)
    end = request.values.get("end_at", end)
    cls = request.values.get("car_class", "")
    if request.method == "POST":
        f = request.form
        try:
            bid = rental.create_booking(int(f["car_id"]), int(f["customer_id"]), start, end, f.getlist("extras"),
                                        int(f["pickup_branch"]), int(f["return_branch"]), g.user["id"])
            db.audit(who(), "booking.create", f"№{bid}")
            flash(f"Брондау №{bid} құрылды", "ok")
            return redirect(url_for("views.booking_detail", booking_id=bid))
        except (rental.RentalError, KeyError, ValueError) as exc:
            flash(f"Брондалмады: {exc}", "error")
    try:
        cars_av = rental.available_cars(start, end, cls)
        days = rental.rental_days(start, end)
    except (rental.RentalError, ValueError) as exc:
        flash(str(exc), "error")
        cars_av, days = [], 0
    quotes = {c["id"]: rental.quote(c, start, end, []) for c in cars_av} if days else {}
    return render_template("booking_new.html", start=start, end=end, cls=cls, cars=cars_av, quotes=quotes, days=days,
                           customers=db.query("SELECT * FROM customers WHERE blacklisted=0 ORDER BY full_name"),
                           branches=db.query("SELECT * FROM branches"), sel_car=request.values.get("car_id", ""))


@bp.route("/bookings/<int:booking_id>", methods=["GET", "POST"])
@login_required
def booking_detail(booking_id):
    b = db.query("SELECT b.*, c.brand, c.model, c.plate, c.car_class, c.mileage AS car_mileage, cu.full_name, cu.phone, cu.iin, "
                 "cu.license_no, pb.name pick_name, rb.name ret_name FROM bookings b JOIN cars c ON c.id=b.car_id "
                 "JOIN customers cu ON cu.id=b.customer_id JOIN branches pb ON pb.id=b.pickup_branch "
                 "JOIN branches rb ON rb.id=b.return_branch WHERE b.id=?", (booking_id,), one=True) or abort(404)
    if request.method == "POST":
        if g.user["role"] not in STAFF:
            abort(403)
        a, f = request.form.get("action"), request.form
        try:
            if a == "pay":
                amount = float(f["amount"])
                if amount <= 0 or f["kind"] not in ("rental", "deposit", "deposit_refund", "penalty") \
                        or f["method"] not in ("cash", "card", "kaspi"):
                    raise rental.RentalError("Төлем деректері қате")
                bal = rental.balance(booking_id)
                if f["kind"] == "deposit_refund" and amount > bal["deposit_held"]:
                    raise rental.RentalError("Қайтарылатын сома ұсталған кепілден көп")
                db.execute("INSERT INTO payments (booking_id, amount, kind, method, ts, user_id) VALUES (?,?,?,?,?,?)",
                           (booking_id, amount, f["kind"], f["method"], db.now_iso(), g.user["id"]))
                db.audit(who(), "payment", f"№{booking_id}: {f['kind']} {amount:.0f} ₸ ({f['method']})")
                flash("Төлем тіркелді", "ok")
            elif a == "checkout":
                rental.checkout(booking_id, int(f["mileage"]), int(f["fuel"]), f.get("notes", ""))
                db.audit(who(), "booking.checkout", f"№{booking_id}")
                flash("Көлік клиентке берілді", "ok")
            elif a == "checkin":
                ch = rental.checkin(booking_id, int(f["mileage"]), int(f["fuel"]), float(f.get("damage") or 0), f.get("notes", ""))
                db.audit(who(), "booking.checkin", f"№{booking_id}: қосымша {ch['total']} ₸")
                flash(f"Көлік қабылданды. Қосымша төлем: {ch['total']:,} ₸".replace(",", " "), "ok")
            elif a == "cancel" and b["status"] == "reserved":
                db.execute("UPDATE bookings SET status='cancelled' WHERE id=?", (booking_id,))
                db.audit(who(), "booking.cancel", f"№{booking_id}")
                flash("Брондау жойылды", "ok")
            elif a == "no_show" and b["status"] == "reserved":
                db.execute("UPDATE bookings SET status='no_show' WHERE id=?", (booking_id,))
                db.audit(who(), "booking.no_show", f"№{booking_id}")
            else:
                raise rental.RentalError("Бұл әрекетті орындауға болмайды")
        except (rental.RentalError, KeyError, ValueError) as exc:
            flash(f"Қате: {exc}", "error")
        return redirect(url_for("views.booking_detail", booking_id=booking_id))
    pays = db.query("SELECT p.*, u.username FROM payments p LEFT JOIN users u ON u.id=p.user_id WHERE booking_id=? ORDER BY p.id",
                    (booking_id,))
    charges = json.loads(b["charges_json"]) if b["charges_json"] else None
    return render_template("booking_detail.html", b=b, pays=pays, bal=rental.balance(booking_id),
                           extras=json.loads(b["extras"]), charges=charges, cls=rental.CAR_CLASSES[b["car_class"]])


@bp.route("/bookings/<int:booking_id>/contract")
@login_required
def contract(booking_id):
    b = db.query("SELECT b.*, c.brand, c.model, c.plate, c.vin, c.year, c.color, c.car_class, cu.*, b.id AS bid, "
                 "pb.name pick_name, pb.address pick_addr FROM bookings b JOIN cars c ON c.id=b.car_id "
                 "JOIN customers cu ON cu.id=b.customer_id JOIN branches pb ON pb.id=b.pickup_branch WHERE b.id=?",
                 (booking_id,), one=True) or abort(404)
    return render_template("contract.html", b=b, extras=json.loads(b["extras"]), cls=rental.CAR_CLASSES[b["car_class"]],
                           today=db.now().date().isoformat())


# ------------------------------------------------------------------ клиенттер

@bp.route("/customers", methods=["GET", "POST"])
@login_required
def customers():
    if request.method == "POST":
        if g.user["role"] not in STAFF:
            abort(403)
        f = request.form
        iin = f.get("iin", "").strip()
        if not rental.valid_iin(iin):
            flash("ЖСН қате (12 цифр және бақылау цифры)", "error")
        elif db.query("SELECT 1 FROM customers WHERE iin=?", (iin,), one=True):
            flash("Бұл ЖСН-мен клиент бар", "error")
        else:
            cid = db.execute("INSERT INTO customers (full_name, iin, phone, email, birth_date, license_no, license_issued, "
                             "license_until, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                             (f["full_name"].strip(), iin, f["phone"], f.get("email", ""), f["birth_date"], f["license_no"],
                              f["license_issued"], f["license_until"], db.now_iso()))
            db.audit(who(), "customer.add", f["full_name"])
            flash("Клиент қосылды", "ok")
            return redirect(url_for("views.customer_detail", cid=cid))
        return redirect(url_for("views.customers"))
    q = request.args.get("q", "").strip()
    sql = ("SELECT cu.*, (SELECT COUNT(*) FROM bookings b WHERE b.customer_id=cu.id AND b.status='completed') n, "
           "(SELECT COALESCE(SUM(total + COALESCE(extra_charges,0)),0) FROM bookings b WHERE b.customer_id=cu.id AND b.status='completed') rev "
           "FROM customers cu")
    rows = db.query(sql + " WHERE cu.full_name LIKE ? OR cu.iin LIKE ? OR cu.phone LIKE ? ORDER BY rev DESC",
                    (f"%{q}%", f"%{q}%", f"%{q}%")) if q else db.query(sql + " ORDER BY rev DESC")
    return render_template("customers.html", rows=rows, q=q)


@bp.route("/customers/<int:cid>", methods=["GET", "POST"])
@login_required
def customer_detail(cid):
    c = db.query("SELECT * FROM customers WHERE id=?", (cid,), one=True) or abort(404)
    if request.method == "POST":
        if g.user["role"] not in STAFF:
            abort(403)
        bl = 1 if request.form.get("blacklisted") else 0
        db.execute("UPDATE customers SET blacklisted=?, notes=? WHERE id=?", (bl, request.form.get("notes", ""), cid))
        db.audit(who(), "customer.update", f"{c['full_name']}: қара тізім={bl}")
        return redirect(url_for("views.customer_detail", cid=cid))
    hist = db.query("SELECT b.*, ca.brand, ca.model, ca.plate FROM bookings b JOIN cars ca ON ca.id=b.car_id "
                    "WHERE b.customer_id=? ORDER BY b.start_at DESC", (cid,))
    age = int(rental.years_between(date.fromisoformat(c["birth_date"]), db.now().date()))
    exp = round(rental.years_between(date.fromisoformat(c["license_issued"]), db.now().date()), 1)
    return render_template("customer_detail.html", c=c, hist=hist, age=age, exp=exp)


# ------------------------------------------------------------------ техникалық қызмет көрсету

@bp.route("/maintenance", methods=["GET", "POST"])
@roles_required("admin", "manager", "mechanic")
def maintenance():
    if request.method == "POST":
        f = request.form
        try:
            if f.get("action") == "done":
                m = db.query("SELECT * FROM maintenance WHERE id=?", (int(f["mid"]),), one=True)
                db.execute("UPDATE maintenance SET status='done', cost=?, end_date=? WHERE id=?",
                           (float(f.get("cost") or m["cost"]), db.now().date().isoformat(), m["id"]))
                car = db.query("SELECT * FROM cars WHERE id=?", (m["car_id"],), one=True)
                upd_km = (car["mileage"] // 10000 + 1) * 10000 if m["kind"] == "ТО" else car["next_service_km"]
                if car["status"] == "maintenance":
                    db.execute("UPDATE cars SET status='available', next_service_km=? WHERE id=?", (upd_km, car["id"]))
                db.audit(who(), "maintenance.done", f"{car['plate']}: {m['kind']}")
                flash("Жұмыс аяқталды, көлік қайта қолжетімді", "ok")
            else:
                car_id = int(f["car_id"])
                if f["start_date"] > f["end_date"]:
                    raise ValueError("Аяқталу күні басталу күнінен ерте")
                active = db.query("SELECT 1 FROM bookings WHERE car_id=? AND status='active'", (car_id,), one=True)
                if active:
                    raise ValueError("Көлік қазір жалда")
                clash = db.query("SELECT id FROM bookings WHERE car_id=? AND status='reserved' AND substr(start_at,1,10) <= ? "
                                 "AND substr(end_at,1,10) >= ?", (car_id, f["end_date"], f["start_date"]), one=True)
                if clash:
                    raise ValueError(f"Бұл күндері брондау бар (№{clash['id']})")
                db.execute("INSERT INTO maintenance (car_id, kind, description, cost, start_date, end_date, status) VALUES (?,?,?,?,?,?, 'planned')",
                           (car_id, f["kind"], f.get("description", ""), float(f.get("cost") or 0), f["start_date"], f["end_date"]))
                if f["start_date"] <= db.now().date().isoformat():
                    db.execute("UPDATE cars SET status='maintenance' WHERE id=?", (car_id,))
                db.audit(who(), "maintenance.add", f"car={car_id} {f['kind']}")
                flash("Жоспарланды", "ok")
        except (ValueError, KeyError) as exc:
            flash(f"Қате: {exc}", "error")
        return redirect(url_for("views.maintenance"))
    rows = db.query("SELECT m.*, c.brand, c.model, c.plate FROM maintenance m JOIN cars c ON c.id=m.car_id "
                    "ORDER BY CASE m.status WHEN 'done' THEN 1 ELSE 0 END, m.start_date DESC")
    return render_template("maintenance.html", rows=rows, cars=db.query("SELECT * FROM cars ORDER BY brand"),
                           alerts=rental.alerts(), today=db.now().date().isoformat())


# ------------------------------------------------------------------ есептер

@bp.route("/reports")
@roles_required(*STAFF)
def reports():
    period = int(request.args.get("days", 90))
    since = db.iso(db.now() - timedelta(days=period))
    cars_rep = db.query(
        "SELECT c.id, c.brand, c.model, c.plate, c.car_class, COUNT(b.id) n, COALESCE(SUM(b.days),0) d, "
        "COALESCE(SUM(b.total + COALESCE(b.extra_charges,0)),0) rev FROM cars c LEFT JOIN bookings b ON b.car_id=c.id "
        "AND b.status='completed' AND b.start_at >= ? GROUP BY c.id ORDER BY rev DESC", (since,))
    mcost = {r["car_id"]: r["s"] for r in db.query("SELECT car_id, SUM(cost) s FROM maintenance WHERE start_date >= ? GROUP BY car_id",
                                                     (since[:10],))}
    rows = [dict(r, util=round(100 * r["d"] / period), mcost=mcost.get(r["id"], 0), profit=r["rev"] - mcost.get(r["id"], 0))
            for r in cars_rep]
    by_method = db.query("SELECT method, SUM(amount) s FROM payments WHERE kind IN ('rental','penalty') AND ts >= ? GROUP BY method",
                         (since,))
    by_source = db.query("SELECT source, COUNT(*) n FROM bookings WHERE created_at >= ? GROUP BY source", (since,))
    extras = {}
    for r in db.query("SELECT extras, days FROM bookings WHERE status='completed' AND start_at >= ?", (since,)):
        for e in json.loads(r["extras"]):
            extras[e] = extras.get(e, 0) + r["days"] * rental.EXTRAS[e][1]
    totals = {"rev": sum(r["rev"] for r in rows), "mcost": sum(r["mcost"] for r in rows),
              "util": round(sum(r["util"] for r in rows) / len(rows)) if rows else 0}
    return render_template("reports.html", rows=rows, period=period, by_method=by_method, by_source=by_source,
                           extras=extras, totals=totals)


@bp.route("/audit")
@roles_required("admin")
def audit_page():
    return render_template("audit.html", rows=db.query("SELECT * FROM audit_log ORDER BY id DESC LIMIT 300"))
