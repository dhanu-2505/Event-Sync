import sys
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import create_app
from app.extensions import db
from app.models import AuditLog, Capacity, Event, Session, User


KOLKATA = ZoneInfo("Asia/Kolkata")


def kolkata_datetime(text):
    return datetime.strptime(text, "%Y-%m-%d %I:%M %p").replace(
        tzinfo=KOLKATA
    ).replace(tzinfo=None)


EVENT_SPECS = [
    {
        "title": "AI & Emerging Technologies Workshop",
        "venue": "Main Seminar Hall",
        "starts_at": kolkata_datetime("2026-12-20 09:00 AM"),
        "ends_at": kolkata_datetime("2026-12-20 01:00 PM"),
        "capacity": 100,
        "status": "published",
        "description": (
            "An interactive workshop exploring Artificial Intelligence, Machine Learning, "
            "Generative AI and emerging technologies. Participants will learn practical "
            "applications and participate in technical discussions."
        ),
        "sessions": [
            ("Introduction to Artificial Intelligence", "2026-12-20 09:00 AM", "2026-12-20 10:30 AM", 50),
            ("Practical AI Applications", "2026-12-20 11:00 AM", "2026-12-20 01:00 PM", 50),
        ],
    },
    {
        "title": "Full Stack Web Development Bootcamp",
        "venue": "Computer Laboratory – Block A",
        "starts_at": kolkata_datetime("2026-12-22 09:30 AM"),
        "ends_at": kolkata_datetime("2026-12-22 04:00 PM"),
        "capacity": 75,
        "status": "published",
        "description": (
            "A hands-on technical bootcamp covering frontend development, backend "
            "technologies, database integration and building real-world web applications."
        ),
        "sessions": [
            ("Frontend Development", "2026-12-22 09:30 AM", "2026-12-22 12:00 PM", 40),
            ("Backend and Database Integration", "2026-12-22 01:00 PM", "2026-12-22 04:00 PM", 35),
        ],
    },
    {
        "title": "Cybersecurity & Ethical Hacking Workshop",
        "venue": "Innovation Centre",
        "starts_at": kolkata_datetime("2026-12-24 10:00 AM"),
        "ends_at": kolkata_datetime("2026-12-24 03:00 PM"),
        "capacity": 60,
        "status": "published",
        "description": (
            "An educational workshop introducing cybersecurity fundamentals, ethical "
            "hacking concepts, network security and practical approaches to protecting "
            "digital systems."
        ),
        "sessions": [
            ("Cybersecurity Fundamentals", "2026-12-24 10:00 AM", "2026-12-24 12:00 PM", 30),
            ("Network Security and Ethical Hacking Concepts", "2026-12-24 01:00 PM", "2026-12-24 03:00 PM", 30),
        ],
    },
]


def validate_spec(spec):
    if spec["ends_at"] <= spec["starts_at"]:
        raise ValueError(f"Invalid event time range: {spec['title']}")
    session_total = 0
    for name, start_text, end_text, capacity in spec["sessions"]:
        start = kolkata_datetime(start_text)
        end = kolkata_datetime(end_text)
        if end <= start:
            raise ValueError(f"Invalid session time range: {name}")
        if start < spec["starts_at"] or end > spec["ends_at"]:
            raise ValueError(f"Session outside event time range: {name}")
        if capacity < 1:
            raise ValueError(f"Invalid session capacity: {name}")
        session_total += capacity
    if session_total > spec["capacity"]:
        raise ValueError(
            f"Session capacities exceed event capacity: {spec['title']} "
            f"({session_total} > {spec['capacity']})"
        )


app = create_app()

with app.app_context():
    organizers = User.query.filter_by(role="organizer", is_active=True).all()
    if not organizers:
        print("ERROR: No active organizer account exists. Create one through registration/login; no user was invented.")
        raise SystemExit(2)
    if len(organizers) > 1:
        print("Using existing organizer account:")
    organizer = organizers[0]
    print(f"Organizer: id={organizer.id}, name={organizer.name}, email={organizer.email}")

    created_events = []
    created_sessions = []

    try:
        for spec in EVENT_SPECS:
            validate_spec(spec)

            event = Event.query.filter_by(
                organizer_id=organizer.id,
                title=spec["title"],
                venue=spec["venue"],
            ).first()
            if event:
                print(f"Existing event: {spec['title']} (id={event.id})")
                event.description = spec["description"]
                event.venue = spec["venue"]
                event.starts_at = spec["starts_at"]
                event.ends_at = spec["ends_at"]
                event.capacity = spec["capacity"]
                event.status = spec["status"]
                event.banner_url = None
            else:
                event = Event(
                    organizer_id=organizer.id,
                    title=spec["title"],
                    description=spec["description"],
                    venue=spec["venue"],
                    starts_at=spec["starts_at"],
                    ends_at=spec["ends_at"],
                    capacity=spec["capacity"],
                    status=spec["status"],
                    banner_url=None,
                )
                db.session.add(event)
                db.session.flush()
                created_events.append(event.id)
                print(f"Inserted event: {spec['title']} (id={event.id})")

            event_capacity = Capacity.query.filter_by(event_id=event.id).first()
            if not event_capacity:
                db.session.add(Capacity(event_id=event.id, capacity_limit=spec["capacity"]))
            else:
                event_capacity.capacity_limit = spec["capacity"]

            for name, start_text, end_text, session_capacity in spec["sessions"]:
                session = Session.query.filter_by(
                    event_id=event.id,
                    name=name,
                ).first()
                if session:
                    print(f"Existing session: {name} (id={session.id})")
                    session.starts_at = kolkata_datetime(start_text)
                    session.ends_at = kolkata_datetime(end_text)
                    session.capacity = session_capacity
                    session.status = "open"
                    session_capacity_record = Capacity.query.filter_by(session_id=session.id).first()
                    if session_capacity_record:
                        session_capacity_record.capacity_limit = session_capacity
                    continue

                session = Session(
                    event_id=event.id,
                    name=name,
                    starts_at=kolkata_datetime(start_text),
                    ends_at=kolkata_datetime(end_text),
                    capacity=session_capacity,
                    status="open",
                )
                db.session.add(session)
                db.session.flush()
                db.session.add(Capacity(session_id=session.id, capacity_limit=session_capacity))
                created_sessions.append(session.id)
                print(f"Inserted session: {name} (id={session.id})")

            existing_audit = AuditLog.query.filter_by(
                actor_id=organizer.id,
                action="seed_workshop_events",
                entity_type="event",
                entity_id=event.id,
            ).first()
            if not existing_audit:
                db.session.add(AuditLog(
                    actor_id=organizer.id,
                    action="seed_workshop_events",
                    entity_type="event",
                    entity_id=event.id,
                    details={"synthetic": True, "idempotent": True, "title": spec["title"]},
                ))

        db.session.commit()
    except Exception as exc:
        db.session.rollback()
        print(f"ERROR: Seed failed and transaction was rolled back: {exc}")
        raise SystemExit(1)

    print("Inserted event IDs:", created_events)
    print("Inserted session IDs:", created_sessions)

    verification_failed = False
    for spec in EVENT_SPECS:
        event = Event.query.filter_by(
            organizer_id=organizer.id,
            title=spec["title"],
            venue=spec["venue"],
        ).first()
        if not event:
            print(f"VERIFY ERROR: Missing event {spec['title']}")
            verification_failed = True
            continue

        sessions = Session.query.filter_by(event_id=event.id).order_by(Session.starts_at).all()
        session_total = sum(s.capacity for s in sessions)
        print(
            f"VERIFY EVENT id={event.id} title={event.title!r} venue={event.venue!r} "
            f"starts_at={event.starts_at.isoformat()} ends_at={event.ends_at.isoformat()} "
            f"capacity={event.capacity} status={event.status} sessions={len(sessions)} "
            f"session_capacity_total={session_total}"
        )

        if event.capacity != spec["capacity"]:
            print(f"VERIFY ERROR: Capacity mismatch for {event.title}")
            verification_failed = True
        if session_total != spec["capacity"]:
            print(f"VERIFY ERROR: Session total mismatch for {event.title}")
            verification_failed = True

        for session in sessions:
            print(
                f"  VERIFY SESSION id={session.id} name={session.name!r} "
                f"starts_at={session.starts_at.isoformat()} "
                f"ends_at={session.ends_at.isoformat()} "
                f"capacity={session.capacity} status={session.status}"
            )

    if verification_failed:
        raise SystemExit(1)

    print("VERIFICATION PASSED: 3 events and 6 sessions exist in MySQL.")
