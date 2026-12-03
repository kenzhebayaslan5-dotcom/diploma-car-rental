"""AutoRent — автопрокатты басқарудың ақпараттық жүйесі."""
import os

from flask import Flask

from . import db


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("AUTORENT_SECRET_KEY", "dev-change-me"),
        DATABASE=os.path.join(app.instance_path, "autorent.sqlite3"),
    )
    if test_config:
        app.config.update(test_config)
    os.makedirs(app.instance_path, exist_ok=True)

    db.init_app(app)
    with app.app_context():
        db.ensure_schema()

    from .auth import bp as auth_bp
    from .views import bp as views_bp
    from .public import bp as public_bp
    from .api import bp as api_bp

    for b in (auth_bp, views_bp, public_bp, api_bp):
        app.register_blueprint(b)

    @app.template_filter("tg")
    def _tg(v):
        return f"{float(v or 0):,.0f}".replace(",", " ") + " ₸"

    @app.template_filter("num")
    def _num(v):
        return f"{float(v or 0):,.0f}".replace(",", " ")

    @app.template_filter("dt")
    def _dt(v):
        return (v or "").replace("T", " ")[:16]

    return app
