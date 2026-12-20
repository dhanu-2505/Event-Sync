from flask import Flask
from flask_wtf.csrf import CSRFProtect
from config import Config
from app.extensions import db, migrate, login_manager

csrf = CSRFProtect()


def create_app(config_object=None):
    app = Flask(__name__)
    app.config.from_object(config_object or Config)
    if app.config.get("IS_PRODUCTION"):
        if app.config.get("SECRET_KEY") == "development-only-change-me":
            raise RuntimeError("SECRET_KEY is required in production")
        if not app.config.get("SQLALCHEMY_DATABASE_URI"):
            raise RuntimeError("DATABASE_URL or Railway MySQL variables are required in production")
        from werkzeug.middleware.proxy_fix import ProxyFix
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    csrf.init_app(app)

    if app.config.get("CORS_ALLOWED_ORIGINS"):
        from flask_cors import CORS
        CORS(
            app,
            resources={r"/api/*": {"origins": app.config["CORS_ALLOWED_ORIGINS"]}},
            supports_credentials=True,
        )

    from app import models
    from app.routes.auth import auth_bp
    from app.routes.public import public_bp
    from app.routes.organizer import organizer_bp
    from app.routes.checker import checker_bp
    from app.routes.participant import participant_bp
    from app.routes.api import api_bp

    app.register_blueprint(public_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(organizer_bp)
    app.register_blueprint(checker_bp)
    app.register_blueprint(participant_bp)
    app.register_blueprint(api_bp)

    register_errors(app)
    return app


def register_errors(app):
    from flask import render_template

    @app.errorhandler(404)
    def not_found(error):
        return render_template("errors/404.html"), 404

    @app.errorhandler(403)
    def forbidden(error):
        return render_template("errors/403.html"), 403
