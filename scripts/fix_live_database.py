import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import create_app
from app.extensions import db
from app.models import User, Event
from werkzeug.security import generate_password_hash, check_password_hash


app = create_app()

with app.app_context():
    organizer = User.query.filter_by(email="dhanujaasrik@gmail.com").first()
    print(
        "ORGANIZER_BEFORE",
        organizer.id if organizer else None,
        organizer.role if organizer else None,
        organizer.is_active if organizer else None,
    )
    if not organizer or organizer.role != "organizer" or not organizer.is_active:
        raise SystemExit("Target organizer account is missing or not active.")

    event_ids = [1, 2, 3, 4, 5, 6]
    events = Event.query.filter(Event.id.in_(event_ids)).all()
    if len(events) != len(event_ids):
        found = {event.id for event in events}
        raise SystemExit(f"Missing event IDs: {sorted(set(event_ids) - found)}")

    for event in events:
        event.organizer_id = organizer.id

    checker = User.query.filter_by(email="checker@eventsync.test").first()
    if checker is None:
        checker = User(
            name="EventSync Volunteer Checker",
            email="checker@eventsync.test",
            password_hash=generate_password_hash("Checker@123"),
            role="checker",
            is_active=True,
        )
        db.session.add(checker)
    else:
        checker.name = "EventSync Volunteer Checker"
        checker.role = "checker"
        checker.is_active = True
        checker.password_hash = generate_password_hash("Checker@123")

    db.session.commit()

    print(
        "ORGANIZER_AFTER",
        organizer.id,
        organizer.name,
        organizer.email,
        organizer.role,
        organizer.is_active,
    )
    print(
        "EVENT_OWNERSHIP",
        [
            (event.id, event.title, event.organizer_id)
            for event in Event.query.filter(Event.id.in_(event_ids)).order_by(Event.id).all()
        ],
    )
    print(
        "CHECKER",
        checker.id,
        checker.name,
        checker.email,
        checker.role,
        checker.is_active,
        check_password_hash(checker.password_hash, "Checker@123"),
    )
    print("Email: checker@eventsync.test")
    print("Password: Checker@123")
