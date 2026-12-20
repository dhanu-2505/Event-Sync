import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from datetime import datetime, timedelta
from hashlib import sha256
from secrets import token_urlsafe

from werkzeug.security import generate_password_hash

from app import create_app
from app.extensions import db
from app.models import (
    AuditLog,
    Capacity,
    Event,
    Participant,
    ParticipantCode,
    Registration,
    Session,
    User,
)


app = create_app()


def get_or_create_user(name, email, role, password):
    user = User.query.filter_by(email=email).first()
    if user:
        return user
    user = User(
        name=name,
        email=email,
        password_hash=generate_password_hash(password),
        role=role,
        is_active=True,
    )
    db.session.add(user)
    db.session.flush()
    return user


def ensure_demo_privileged_user(name, email, role, password):
    user = User.query.filter_by(email=email).first()
    if not user:
        user = User.query.filter_by(role=role).first()
    if not user:
        user = User(name=name, email=email, role=role, is_active=True)
        db.session.add(user)
        db.session.flush()
    user.name = name
    user.email = email
    user.role = role
    user.is_active = True
    user.password_hash = generate_password_hash(password)
    return user


with app.app_context():
    organizer_password = os.getenv("DEMO_ORGANIZER_PASSWORD", "Organizer123")
    checker_password = os.getenv("DEMO_CHECKER_PASSWORD", "Checker123")

    organizer = ensure_demo_privileged_user(
        "Event Organizer", "organizer@eventsync.test", "organizer", organizer_password
    )
    checker = ensure_demo_privileged_user(
        "Volunteer Checker", "checker@eventsync.test", "checker", checker_password
    )

    participant_specs = (
        ("Dhanu", "dhanu@eventsync.test", "EVT001"),
        ("Kaviya", "kaviya@eventsync.test", "EVT002"),
        ("Dhanujaa", "dhanujaa@eventsync.test", "EVT003"),
    )
    participants = []
    issued_tokens = {}
    for name, email, code in participant_specs:
        user = get_or_create_user(name, email, "participant", "Participant123")
        participant = Participant.query.filter_by(user_id=user.id).first()
        if not participant:
            participant = Participant(
                user_id=user.id,
                participant_code=code,
                organization="Cybernaut Demo",
            )
            db.session.add(participant)
            db.session.flush()
        elif participant.participant_code != code:
            participant.participant_code = code
        participants.append(participant)

        active_code = ParticipantCode.query.filter_by(
            participant_id=participant.id, revoked_at=None
        ).filter(ParticipantCode.expires_at > datetime.utcnow()).first()
        if not active_code:
            raw = token_urlsafe(32)
            active_code = ParticipantCode(
                participant_id=participant.id,
                token_hash=sha256(raw.encode()).hexdigest(),
                expires_at=datetime.utcnow() + timedelta(minutes=15),
            )
            db.session.add(active_code)
            issued_tokens[name] = raw

    event = Event.query.filter_by(
        organizer_id=organizer.id, title="Cybernaut Live Workshop"
    ).first()
    if not event:
        now = datetime.utcnow()
        event = Event(
            organizer_id=organizer.id,
            title="Cybernaut Live Workshop",
            description="A synthetic workshop demonstrating live, secure event check-ins.",
            venue="Cybernaut Lab",
            starts_at=now - timedelta(minutes=30),
            ends_at=now + timedelta(hours=8),
            capacity=100,
            status="published",
        )
        db.session.add(event)
        db.session.flush()
        db.session.add(Capacity(event_id=event.id, capacity_limit=100))

    session_specs = (
        ("Registration & Check-In", 2, 50),
        ("Live Workshop Session", 3, 40),
    )
    sessions = []
    for name, hour_offset, capacity in session_specs:
        session = Session.query.filter_by(event_id=event.id, name=name).first()
        if not session:
            starts = datetime.utcnow() - timedelta(minutes=30)
            session = Session(
                event_id=event.id,
                name=name,
                starts_at=starts,
                ends_at=starts + timedelta(hours=hour_offset),
                capacity=capacity,
                status="open",
            )
            db.session.add(session)
            db.session.flush()
            db.session.add(Capacity(session_id=session.id, capacity_limit=capacity))
        sessions.append(session)

    for participant in participants:
        for session in sessions:
            registration = Registration.query.filter_by(
                participant_id=participant.id, session_id=session.id
            ).first()
            if not registration:
                db.session.add(
                    Registration(
                        participant_id=participant.id,
                        session_id=session.id,
                        status="registered",
                    )
                )

    if not AuditLog.query.filter_by(
        actor_id=organizer.id,
        action="seed_completed",
        entity_type="event",
        entity_id=event.id,
    ).first():
        db.session.add(
            AuditLog(
                actor_id=organizer.id,
                action="seed_completed",
                entity_type="event",
                entity_id=event.id,
                details={"synthetic": True, "participants": 3, "sessions": 2},
            )
        )
    db.session.commit()

    print("EventSync seed is complete.")
    print("Synthetic accounts:")
    print("  organizer@eventsync.test / synthetic local demo password")
    print("  checker@eventsync.test / synthetic local demo password")
    for name, _, _ in participant_specs:
        print(f"  {name.lower()}@eventsync.test / Participant123")
    if issued_tokens:
        print("Fresh 15-minute sample tokens:")
        for name, raw in issued_tokens.items():
            print(f"  {name}: {raw}")
