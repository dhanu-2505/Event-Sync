import sys
from pathlib import Path
from datetime import timedelta

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import create_app
from app.extensions import db
from app.models import Participant, Registration, Session, CheckIn
from app.services.checkin_service import issue_participant_code, utcnow


app = create_app()
app.config["WTF_CSRF_ENABLED"] = False

with app.app_context():
    participant = Participant.query.filter_by(participant_code="EVT-76FRZRBAL9Q").first()
    session = db.session.get(Session, 4)
    registration = Registration.query.filter_by(
        participant_id=participant.id,
        session_id=session.id,
        status="registered",
    ).first()
    if not registration:
        registration = Registration(
            participant_id=participant.id,
            session_id=session.id,
            status="registered",
        )
        db.session.add(registration)
        db.session.flush()
    now = utcnow()
    session.checkin_opens_at = now - timedelta(minutes=30)
    session.checkin_closes_at = now + timedelta(hours=1)
    raw = issue_participant_code(participant, expires_at=utcnow() + timedelta(minutes=15), registration=registration)
    db.session.commit()
    participant_id = participant.id

checker = app.test_client()
login = checker.post(
    "/login/checker",
    data={"email": "checker@eventsync.test", "password": "Checker@123"},
)
payload = {
    "token": raw,
    "event_id": 4,
    "session_id": 4,
    "idempotency_key": "restored-qr-live-test",
}
success = checker.post("/api/checkin/verify", json=payload)
duplicate = checker.post(
    "/api/checkin/verify",
    json={"token": raw, "event_id": 4, "session_id": 4},
)

print("CHECKER_LOGIN", login.status_code)
print("QR_SUCCESS", success.status_code, success.get_json())
print("QR_DUPLICATE", duplicate.status_code, duplicate.get_json())

with app.app_context():
    count = CheckIn.query.filter_by(
        participant_id=participant_id,
        session_id=4,
        status="accepted",
    ).count()
    print("ACCEPTED_CHECKINS", count)
