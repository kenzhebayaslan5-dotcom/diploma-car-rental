"""Кіру, рөлдер (RBAC) және CSRF қорғанысы."""
import functools
import secrets

from flask import Blueprint, abort, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

from . import db, rental

bp = Blueprint("auth", __name__)

ROLE_NAMES = {"admin": "Әкімші", "manager": "Менеджер", "mechanic": "Механик"}


@bp.before_app_request
def load_user():
    uid = session.get("user_id")
    g.user = db.query("SELECT * FROM users WHERE id=?", (uid,), one=True) if uid else None


@bp.app_context_processor
def inject():
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    return {"ROLE_NAMES": ROLE_NAMES, "csrf_token": session["csrf"], "CLASSES": rental.CAR_CLASSES,
            "EXTRAS": rental.EXTRAS, "BSTATUS": rental.BOOKING_STATUS, "CSTATUS": rental.CAR_STATUS}


@bp.before_app_request
def check_csrf():
    if request.method == "POST" and not request.path.startswith("/api/") and request.endpoint != "auth.login":
        if request.form.get("csrf") != session.get("csrf"):
            abort(400, "CSRF токені жарамсыз")


def login_required(view):
    @functools.wraps(view)
    def wrapped(*a, **kw):
        if g.user is None:
            return redirect(url_for("auth.login", next=request.path))
        return view(*a, **kw)
    return wrapped


def roles_required(*roles):
    def deco(view):
        @functools.wraps(view)
        @login_required
        def wrapped(*a, **kw):
            if g.user["role"] not in roles:
                flash("Бұл бетке рұқсатыңыз жоқ", "error")
                return redirect(url_for("views.dashboard"))
            return view(*a, **kw)
        return wrapped
    return deco


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        u = db.query("SELECT * FROM users WHERE username=?", (request.form.get("username", "").strip(),), one=True)
        if u is None or not check_password_hash(u["password_hash"], request.form.get("password", "")):
            db.audit(request.form.get("username", "?"), "auth.fail", request.remote_addr or "")
            flash("Логин немесе құпиясөз қате", "error")
        else:
            session.clear()
            session["user_id"] = u["id"]
            db.audit(u["username"], "auth.login")
            nxt = request.args.get("next", "")
            return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else url_for("views.dashboard"))
    return render_template("login.html")


@bp.route("/logout")
def logout():
    if g.user:
        db.audit(g.user["username"], "auth.logout")
    session.clear()
    return redirect(url_for("auth.login"))
