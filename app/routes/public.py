from flask import Blueprint, render_template
from app.extensions import db
from sqlalchemy.exc import SQLAlchemyError

public_bp = Blueprint("public", __name__)


@public_bp.route("/")
def landing():
    return render_template("public/landing.html")


@public_bp.route("/health")
def health():
    return {"status": "ok"}, 200


@public_bp.route("/health/database")
def database_health():
    try:
        db.session.execute(db.text("SELECT 1"))
        return {"status": "ok", "database": "connected"}, 200
    except SQLAlchemyError:
        db.session.rollback()
        return {"status": "error", "database": "unavailable"}, 503
