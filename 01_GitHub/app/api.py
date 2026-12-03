"""Сыртқы жүйелер мен мобильді қосымшаға арналған REST API.

Аутентификация: `Authorization: Bearer <api_token>`.
"""
import functools
import json

from flask import Blueprint, g, jsonify, request

from . import db, rental

bp = Blueprint("api", __name__, url_prefix="/api/v1")


def token_required(view):
    @functools.wraps(view)
    def wrapped(*a, **kw):
        auth = request.headers.get("Authorization", "")
        token = auth[7:] if auth.startswith("Bearer ") else ""
        user = db.query("SELECT * FROM users WHERE api_token=?", (token,), one=True) if token else None
        if user is None:
            return jsonify(error="unauthorized"), 401
        g.api_user = user
        return view(*a, **kw)
    return wrapped


def car_json(c, q=None):
    d = {"id": c["id"], "brand": c["brand"], "model": c["model"], "year": c["year"], "class": c["car_class"],
         "transmission": c["transmission"], "seats": c["seats"], "price_day": c["price_day"], "status": c["status"]}
    if q:
        d["quote"] = q
    return d


@bp.route("/cars/available")
@token_required
def available():
    start, end = request.args.get("start", ""), request.args.get("end", "")
    try:
        cars = rental.available_cars(start, end, request.args.get("class", ""))
        return jsonify([car_json(c, rental.quote(c, start, end, [])) for c in cars])
    except (rental.RentalError, ValueError) as exc:
        return jsonify(error=str(exc)), 400


@bp.route("/bookings", methods=["POST"])
@token_required
def create():
    if g.api_user["role"] not in ("admin", "manager"):
        return jsonify(error="forbidden"), 403
    d = request.get_json(silent=True) or {}
    try:
        car = db.query("SELECT * FROM cars WHERE id=?", (int(d["car_id"]),), one=True)
        bid = rental.create_booking(car["id"], int(d["customer_id"]), d["start"], d["end"], d.get("extras", []),
                                    car["branch_id"], car["branch_id"], g.api_user["id"], "api")
        db.audit(g.api_user["username"], "api.booking", f"№{bid}")
        return jsonify(id=bid), 201
    except (rental.RentalError, KeyError, ValueError, TypeError) as exc:
        return jsonify(error=str(exc)), 400


@bp.route("/bookings/<int:booking_id>")
@token_required
def get_booking(booking_id):
    b = db.query("SELECT * FROM bookings WHERE id=?", (booking_id,), one=True)
    if b is None:
        return jsonify(error="not found"), 404
    d = dict(b)
    d["extras"] = json.loads(b["extras"])
    d["balance"] = rental.balance(booking_id)
    return jsonify(d)


@bp.route("/stats")
@token_required
def stats():
    st = {r["status"]: r["c"] for r in db.query("SELECT status, COUNT(*) c FROM cars GROUP BY status")}
    return jsonify(cars=st, active_rentals=db.query("SELECT COUNT(*) c FROM bookings WHERE status='active'", one=True)["c"],
                   alerts=[{"level": a[0], "car": a[1], "text": a[2]} for a in rental.alerts()])
