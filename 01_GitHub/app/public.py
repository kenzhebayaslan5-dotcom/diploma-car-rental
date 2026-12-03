"""Клиенттерге арналған онлайн брондау беттері (кірусіз)."""
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from . import db, rental

bp = Blueprint("public", __name__, url_prefix="/book")


def _period():
    from datetime import timedelta
    s = (db.now() + timedelta(days=1)).replace(hour=10, minute=0)
    return request.values.get("start_at", db.iso(s)), request.values.get("end_at", db.iso(s + timedelta(days=3)))


@bp.route("/")
def search():
    start, end = _period()
    cls = request.args.get("car_class", "")
    cars, quotes, err = [], {}, None
    if request.args.get("go"):
        try:
            cars = rental.available_cars(start, end, cls)
            quotes = {c["id"]: rental.quote(c, start, end, []) for c in cars}
        except (rental.RentalError, ValueError) as exc:
            err = str(exc)
    return render_template("public_search.html", start=start, end=end, cls=cls, cars=cars, quotes=quotes, err=err)


@bp.route("/<int:car_id>", methods=["GET", "POST"])
def form(car_id):
    start, end = _period()
    car = db.query("SELECT c.*, b.name branch FROM cars c JOIN branches b ON b.id=c.branch_id WHERE c.id=?", (car_id,), one=True) or abort(404)
    extras = request.form.getlist("extras") if request.method == "POST" else []
    try:
        q = rental.quote(car, start, end, extras)
    except (rental.RentalError, ValueError):
        return redirect(url_for("public.search"))
    if request.method == "POST":
        f = request.form
        iin = f.get("iin", "").strip()
        try:
            if not f.get("agree"):
                raise rental.RentalError("Жалдау шарттарымен келісу қажет")
            if not rental.valid_iin(iin):
                raise rental.RentalError("ЖСН қате енгізілген")
            cust = db.query("SELECT * FROM customers WHERE iin=?", (iin,), one=True)
            if cust is None:
                cid = db.execute("INSERT INTO customers (full_name, iin, phone, email, birth_date, license_no, license_issued, "
                                 "license_until, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                                 (f["full_name"].strip(), iin, f["phone"].strip(), f.get("email", ""), f["birth_date"],
                                  f["license_no"].strip(), f["license_issued"], f["license_until"], db.now_iso()))
            else:
                cid = cust["id"]
            bid = rental.create_booking(car_id, cid, start, end, extras, car["branch_id"], car["branch_id"], None, "online")
            db.audit("online", "booking.online", f"№{bid} {car['plate']}")
            return redirect(url_for("public.done", booking_id=bid))
        except (rental.RentalError, KeyError, ValueError) as exc:
            flash(str(exc), "error")
    return render_template("public_form.html", car=car, q=q, start=start, end=end, f=request.form)


@bp.route("/done/<int:booking_id>")
def done(booking_id):
    b = db.query("SELECT b.id, b.start_at, b.end_at, b.total, b.deposit, c.brand, c.model, br.name branch, br.address "
                 "FROM bookings b JOIN cars c ON c.id=b.car_id JOIN branches br ON br.id=b.pickup_branch "
                 "WHERE b.id=? AND b.source='online'", (booking_id,), one=True) or abort(404)
    return render_template("public_done.html", b=b)
