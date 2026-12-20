import sys
from pathlib import Path
from datetime import timedelta
from hashlib import sha256

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import create_app
from app.extensions import db
from app.models import Participant, ParticipantCode, Registration, Session, CheckIn
from app.services.checkin_service import issue_participant_code, utcnow


app = create_app()
app.config["WTF_CSRF_ENABLED"] = False

with app.app_context():
    participant = Participant.query.filter_by(participant_code="EVT002").first()
    participant_id = participant.id
    session = db.session.get(Session, 5)
    registration = Registration.query.filter_by(
        participant_id=participant_id,
        session_id=session.id,
        status="registered",
    ).first()
    if not registration:
        registration = Registration(
            participant_id=participant_id,
            session_id=session.id,
            status="registered",
        )
        db.session.add(registration)
        db.session.flush()

    existing = CheckIn.query.filter_by(
        participant_id=participant_id,
        session_id=session.id,
        status="accepted",
    ).first()
    if existing:
        db.session.delete(existing)

    old_raw = issue_participant_code(participant, utcnow() + timedelta(minutes=15), registration)
    db.session.commit()
    old_code = ParticipantCode.query.filter_by(
        participant_id=participant_id,
        registration_id=registration.id,
    ).order_by(ParticipantCode.id.desc()).first()
    old_code_binding = (
        old_code.registration_id,
        old_code.session_id,
    )

    refreshed_raw = issue_participant_code(participant, utcnow() + timedelta(minutes=15), registration)
    db.session.commit()

    expired_raw = f"expired-workflow-test-token-{__import__('uuid').uuid4()}"
    db.session.add(ParticipantCode(
        participant_id=participant.id,
        registration_id=registration.id,
        session_id=session.id,
        token_hash=sha256(expired_raw.encode()).hexdigest(),
        expires_at=utcnow() - timedelta(minutes=1),
    ))
    db.session.commit()

checker = app.test_client()
login = checker.post(
    "/login/checker",
    data={"email": "checker@eventsync.test", "password": "Checker@123"},
)

old_result = checker.post(
    "/api/checkin/verify",
    json={"token": old_raw, "event_id": 4, "session_id": 5},
)
expired_result = checker.post(
    "/api/checkin/verify",
    json={"token": expired_raw, "event_id": 4, "session_id": 5},
)
success = checker.post(
    "/api/checkin/verify",
    json={
        "token": refreshed_raw,
        "event_id": 4,
        "session_id": 5,
        "idempotency_key": "expiry-refresh-success",
    },
)
duplicate = checker.post(
    "/api/checkin/verify",
    json={"token": refreshed_raw, "event_id": 4, "session_id": 5},
)

print("CHECKER_LOGIN", login.status_code)
print("NEW_TOKEN_CODE_BOUND", old_code_binding[0], old_code_binding[1])
print("OLD_REVOKED", old_result.status_code, old_result.get_json())
print("EXPIRED", expired_result.status_code, expired_result.get_json())
print("REFRESHED_SUCCESS", success.status_code, success.get_json())
print("DUPLICATE", duplicate.status_code, duplicate.get_json())

with app.app_context():
    print(
        "ACCEPTED_COUNT",
        CheckIn.query.filter_by(
            participant_id=participant_id,
            session_id=5,
            status="accepted",
        ).count(),
    )
