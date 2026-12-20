from flask import Blueprint, render_template
from app.extensions import db
from sqlalchemy.exc import SQLAlchemyError
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from alembic.config import Config as AlembicConfig
from alembic.util import CommandError
import os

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
        connection = db.engine.connect()
        context = MigrationContext.configure(connection)
        current_revision = context.get_current_revision()
        connection.close()
        alembic = AlembicConfig("migrations/alembic.ini")
        alembic.set_main_option(
            "script_location",
            os.path.join(os.path.abspath(os.getcwd()), "migrations"),
        )
        head_revision = ScriptDirectory.from_config(alembic).get_current_head()
        migrations_ready = current_revision == head_revision
        return {
            "status": "ok" if migrations_ready else "warning",
            "database": "connected",
            "migration_current": current_revision,
            "migration_head": head_revision,
            "migrations_ready": migrations_ready,
        }, 200 if migrations_ready else 503
    except (SQLAlchemyError, CommandError, OSError):
        db.session.rollback()
        return {"status": "error", "database": "unavailable"}, 503
