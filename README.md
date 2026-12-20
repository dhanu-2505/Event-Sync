# EventSync - Live Workshop Check-In

EventSync is a Flask + MySQL workshop registration and attendance platform for organizers, volunteer checkers, and participants.

## Requirements

- Python 3.11 or newer
- XAMPP MySQL 8+ on port 3306
- Modern browser with camera support

## Local setup

1. Start MySQL from XAMPP.
2. Create the local environment:

```powershell
py -3.13 -m venv .venv
.\\.venv\\Scripts\\Activate.ps1
pip install -r requirements.txt
```

3. Copy `.env.example` to `.env` and set `SECRET_KEY` and database credentials. The default local database is `eventsync_db`.
4. Initialize the schema:

```powershell
flask --app run.py db upgrade
python scripts/seed.py
flask --app run.py run
```

Open `http://127.0.0.1:5000`.

## Demo accounts

### Local-only setup guide

These are synthetic local credentials only:

- Organizer: `organizer@eventsync.test` / `Organizer123`
- Checker: `checker@eventsync.test` / `Checker123`
- Participants: `dhanu@eventsync.test`, `kaviya@eventsync.test`, `dhanujaa@eventsync.test` / `Participant123`

The seed script uses safe password hashing and is idempotent. Fresh synthetic check-in tokens are printed once when they are created.

## Tests

```powershell
.\\.venv\\Scripts\\python.exe -m pytest -q
```

## Database operations

- Create a migration: `flask --app run.py db migrate -m "Describe change"`
- Apply migrations: `flask --app run.py db upgrade`
- Roll back one migration: `flask --app run.py db downgrade`
- Health: `GET /health/database`

Do not drop or truncate the existing `event sync` database. It is not used by the application and was left unchanged during setup.

## Railway deployment

Set `SECRET_KEY`, `DATABASE_URL`, `FLASK_ENV=production`, and `APP_BASE_URL` in Railway. Railway MySQL URLs beginning with `mysql://` are normalized in `config.py` to `mysql+pymysql://`.

Required Railway variables:

- `SECRET_KEY`: generate with `python -c "import secrets; print(secrets.token_hex(32))"`
- `DATABASE_URL`: Railway MySQL connection URL
- `FLASK_ENV=production`
- `APP_BASE_URL=https://your-railway-domain`

Optional:

- `ORGANIZER_SETUP_TOKEN`: only required for secured first-time organizer setup

Production migration and startup:

```bash
flask --app wsgi db upgrade
gunicorn wsgi:app --bind 0.0.0.0:$PORT --workers 2 --timeout 120
```

Procfile start command:

```text
web: gunicorn wsgi:app --bind 0.0.0.0:$PORT --workers 2 --timeout 120
```

Run `flask --app run.py db upgrade` once per deployment/release. Seed only a new production database explicitly.

## Safe XAMPP-to-Railway data migration

The data migration script is dry-run by default and never runs automatically.

```powershell
$env:SOURCE_DATABASE_URL="mysql+pymysql://root:@127.0.0.1:3306/eventsync_db"
$env:DESTINATION_DATABASE_URL="mysql+pymysql://USER:PASSWORD@HOST:PORT/DATABASE"
python scripts/migrate_xampp_to_railway.py
```

Only after reviewing the dry-run report, and with explicit approval, execute:

```powershell
python scripts/migrate_xampp_to_railway.py --execute
```

The script preserves IDs where destination IDs are unused, skips existing destination IDs, migrates in foreign-key dependency order, and copies only unexpired, unrevoked QR token records. It does not print passwords, password hashes, or secrets.

## Render deployment

This repository is a server-rendered Flask application. It does not contain React, Vite, TypeScript, or a separate frontend directory, so Vercel is not required and Render should host the complete Flask application.

Render configuration:

```text
Build command: pip install -r requirements.txt
Start command: gunicorn wsgi:app --bind 0.0.0.0:$PORT --workers 2 --timeout 120
Health check: /health
Database health check: /health/database
```

Required Render environment variables:

- `FLASK_ENV=production`
- `SECRET_KEY`
- `DATABASE_URL`
- `APP_BASE_URL=https://your-eventsync.onrender.com`

Optional:

- `CORS_ALLOWED_ORIGINS=https://your-vercel-domain.vercel.app`
- `SESSION_COOKIE_SAMESITE=Lax`
- `ORGANIZER_SETUP_TOKEN`

Deploy by selecting the GitHub repository and using `render.yaml`, or configure the web service manually with the commands above. The existing Jinja templates, static CSS, JavaScript, QR scanner, and Flask sessions are served directly by Render; a separate Vercel frontend would require an architecture change and is not needed for deployment.

## Main routes

- `/` public landing
- `/login`, `/register`, `/forgot-password`
- `/organizer/dashboard`, `/organizer/events`
- `/checker/dashboard`
- `/participant/dashboard`
- `/api/dashboard/live`
- `/api/reports/export` and `/organizer/reports/attendance.csv`
