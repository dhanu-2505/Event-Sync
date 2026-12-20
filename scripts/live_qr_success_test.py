import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import create_app
from app.extensions import db
from app.models import Participant, ParticipantCode, Registration, Session, CheckIn
from app.services.checkin_service import issue_participant_code


app = create_app()
app.config["WTF_CSRF_ENABLED"] = False

with app.app_context():
    participant = Participant.query.filter_by(participant_code="EVT003").first()
    session = db.session.get(Session, 5)
    if not participant or not session:
        raise SystemExit("Required live test participant or session not found.")

    registration = Registration.query.filter_by(
        participant_id=participant.id,
        session_id=session.id,
    ).first()
    if not registration:
        registration = Registration(
            participant_id=participant.id,
            session_id=session.id,
            status="registered",
        )
        db.session.add(registration)
        db.session.flush()
    elif registration.status != "registered":
        registration.status = "registered"
        db.session.flush()

    raw = issue_participant_code(
        participant,
        session.ends_at,
        registration,
    )
    db.session.commit()
    fingerprint = ParticipantCode.query.filter_by(
        participant_id=participant.id,
        registration_id=registration.id,
    ).order_by(ParticipantCode.id.desc()).first()
    print(
        "LIVE_QR_SETUP",
        "participant=EVT003",
        f"registration_id={registration.id}",
        f"session_id={session.id}",
        f"event_id={session.event_id}",
        f"code_record_id={fingerprint.id}",
    )
    participant_id = participant.id

checker = app.test_client()
login = checker.post(
    "/login/checker",
    data={"email": "checker@eventsync.test", "password": "Checker@123"},
)
payload = {
    "token": raw,
    "event_id": 4,
    "session_id": 5,
    "idempotency_key": f"live-qr-success-test-{__import__('uuid').uuid4()}",
}
first = checker.post("/api/checkin/verify", json=payload)
duplicate_payload = {
    "token": raw,
    "event_id": 4,
    "session_id": 5,
}
second = checker.post("/api/checkin/verify", json=duplicate_payload)

print("CHECKER_LOGIN", login.status_code)
print("FIRST", first.status_code, first.get_json())
print("SECOND", second.status_code, second.get_json())

with app.app_context():
    count = CheckIn.query.filter_by(
        participant_id=participant_id,
        session_id=5,
        status="accepted",
    ).count()
    print("ACCEPTED_CHECKINS", count)
