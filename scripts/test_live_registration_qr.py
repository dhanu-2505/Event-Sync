import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import create_app
from app.extensions import db
from app.models import Participant, Registration, Session, AuditLog
from app.services.checkin_service import issue_participant_code


app = create_app()

with app.app_context():
    participant = Participant.query.filter_by(participant_code="EVT001").first()
    if not participant:
        raise SystemExit("Participant EVT001 not found.")

    session = db.session.get(Session, 4)
    if not session:
        raise SystemExit("Session 4 not found.")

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
    elif registration.status != "registered":
        registration.status = "registered"

    db.session.flush()
    raw = issue_participant_code(participant, session.ends_at)
    db.session.add(
        AuditLog(
            actor_id=participant.user_id,
            action="test_registration",
            entity_type="registration",
            entity_id=registration.id,
            details={"session_id": session.id},
        )
    )
    db.session.commit()

    print(
        "PARTICIPANT_REGISTRATION",
        registration.id,
        participant.participant_code,
        session.id,
        registration.status,
    )
    print("RAW_TICKET_TOKEN", raw)
