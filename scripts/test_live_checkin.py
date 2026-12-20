import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import create_app


app = create_app()
app.config["WTF_CSRF_ENABLED"] = False
checker = app.test_client()

login = checker.post(
    "/login/checker",
    data={
        "email": "checker@eventsync.test",
        "password": "Checker@123",
    },
)
print("CHECKER_LOGIN", login.status_code, login.location)

token = "9vunSw5yVS0K0vm9yo1zcPn7ni4uc7riPUS7NOxy6Jo"
payload = {
    "token": token,
    "event_id": 4,
    "session_id": 4,
    "idempotency_key": "live-verification-key",
}
first = checker.post("/api/checkin/verify", json=payload)
second = checker.post("/api/checkin/verify", json=payload)

print("FIRST_CHECKIN", first.status_code, first.get_json())
print("SECOND_CHECKIN", second.status_code, second.get_json())
