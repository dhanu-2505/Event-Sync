import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    ENVIRONMENT = os.getenv("FLASK_ENV", "development").lower()
    IS_PRODUCTION = (
        ENVIRONMENT == "production"
        or bool(os.getenv("RAILWAY_ENVIRONMENT"))
        or bool(os.getenv("RENDER"))
    )
    SECRET_KEY = os.getenv("SECRET_KEY", "development-only-change-me")
    TIMEZONE = "Asia/Kolkata"
    ORGANIZER_SETUP_TOKEN = os.getenv("ORGANIZER_SETUP_TOKEN", "")
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    WTF_CSRF_ENABLED = True
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = os.getenv("SESSION_COOKIE_SAMESITE", "Lax")
    SESSION_COOKIE_SECURE = IS_PRODUCTION
    CORS_ALLOWED_ORIGINS = [
        origin.strip()
        for origin in os.getenv("CORS_ALLOWED_ORIGINS", "").split(",")
        if origin.strip()
    ]
    APP_BASE_URL = os.getenv("APP_BASE_URL", "http://127.0.0.1:5000")

    raw_url = (
        os.getenv("DATABASE_URL")
        or os.getenv("MYSQL_URL")
        or os.getenv("MYSQL_PUBLIC_URL")
    )
    if not raw_url:
        mysql_host = os.getenv("MYSQLHOST")
        mysql_port = os.getenv("MYSQLPORT")
        mysql_user = os.getenv("MYSQLUSER")
        mysql_password = os.getenv("MYSQLPASSWORD")
        mysql_database = os.getenv("MYSQLDATABASE")
        if all((mysql_host, mysql_port, mysql_user, mysql_database)):
            from urllib.parse import quote_plus
            password = quote_plus(mysql_password or "")
            raw_url = (
                f"mysql+pymysql://{quote_plus(mysql_user)}:{password}"
                f"@{mysql_host}:{mysql_port}/{mysql_database}"
            )
    if not raw_url and not IS_PRODUCTION:
        raw_url = "mysql+pymysql://root:@127.0.0.1:3306/eventsync_db"
    if not raw_url:
        raw_url = ""
    if raw_url.startswith("mysql://"):
        raw_url = raw_url.replace("mysql://", "mysql+pymysql://", 1)
    if raw_url.startswith("mysql2://"):
        raw_url = raw_url.replace("mysql2://", "mysql+pymysql://", 1)
    SQLALCHEMY_DATABASE_URI = raw_url
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
        "pool_recycle": 280,
        "pool_timeout": int(os.getenv("DB_POOL_TIMEOUT", "30")),
        "connect_args": {
            "connect_timeout": int(os.getenv("DB_CONNECT_TIMEOUT", "10")),
            "charset": "utf8mb4",
        },
    }
