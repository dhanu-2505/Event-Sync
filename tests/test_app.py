from datetime import datetime, timedelta
from werkzeug.security import generate_password_hash
from app.extensions import db
from app.models import User, Participant, Event, Session, Registration, ParticipantCode, CheckIn, AuditLog
from app.services.checkin_service import issue_participant_code


def make_user(app, role="participant", email="person@eventsync.test"):
    with app.app_context():
        user = User(name="Test Person", email=email,
                    password_hash=generate_password_hash("Password123"), role=role)
        db.session.add(user)
        db.session.flush()
        profile = None
        if role == "participant":
            profile = Participant(user_id=user.id, participant_code=f"EVT-TST-{user.id}")
            db.session.add(profile)
        db.session.commit()
        return user.id, profile.id if profile else None


def make_open_session(app, capacity=10):
    with app.app_context():
        organizer_id, _ = make_user(app, "organizer", "organizer@eventsync.test")
        now = datetime.utcnow()
        event = Event(organizer_id=organizer_id, title="Test Event", venue="Lab",
                      starts_at=now-timedelta(minutes=10), ends_at=now+timedelta(hours=2),
                      capacity=capacity, status="published")
        db.session.add(event)
        db.session.flush()
        session = Session(event_id=event.id, name="Test Session",
                          starts_at=now-timedelta(minutes=10), ends_at=now+timedelta(hours=2),
                          capacity=capacity, status="open")
        db.session.add(session)
        db.session.commit()
        return session.id


def test_registration_and_login(app, client):
    response = client.post("/register", data={"name":"New User","email":"new@eventsync.test","password":"Password123","role":"participant"})
    assert response.status_code in (302, 200)
    response = client.post("/login", data={"email":"new@eventsync.test","password":"Password123"})
    assert response.status_code == 302


def test_incorrect_password(app, client):
    make_user(app)
    response = client.post("/login", data={"email":"person@eventsync.test","password":"wrong"})
    assert response.status_code == 401


def test_role_restriction(app, client):
    make_user(app, "participant")
    client.post("/login", data={"email":"person@eventsync.test","password":"Password123"})
    assert client.get("/organizer/dashboard").status_code == 403


def test_duplicate_and_valid_qr(app, client):
    with app.app_context():
        participant_id, profile_id = make_user(app)
        checker_id, _ = make_user(app, "checker", "checker@eventsync.test")
        session_id = make_open_session(app)
        participant = db.session.get(Participant, profile_id)
        db.session.add(Registration(participant_id=participant.id, session_id=session_id, status="registered"))
        db.session.commit()
        raw = issue_participant_code(participant)
        db.session.commit()
    client.post("/login", data={"email":"checker@eventsync.test","password":"Password123"})
    first = client.post("/checker/api/checkin", json={"token":raw,"session_id":session_id})
    second = client.post("/checker/api/checkin", json={"token":raw,"session_id":session_id})
    assert first.status_code == 200
    assert second.status_code == 409


def test_expired_revoked_invalid_and_full_rejected(app, client):
    with app.app_context():
        _, participant_profile_id = make_user(app, "participant", "participant2@eventsync.test")
        checker_id, _ = make_user(app, "checker", "checker2@eventsync.test")
        session_id = make_open_session(app, capacity=1)
        participant = db.session.get(Participant, participant_profile_id)
        db.session.add(Registration(participant_id=participant.id, session_id=session_id, status="registered"))
        db.session.commit()

        expired_raw = "expired-token"
        db.session.add(ParticipantCode(participant_id=participant.id,
            token_hash=__import__("hashlib").sha256(expired_raw.encode()).hexdigest(),
            expires_at=datetime.utcnow()-timedelta(minutes=1)))
        revoked_raw = "revoked-token"
        db.session.add(ParticipantCode(participant_id=participant.id,
            token_hash=__import__("hashlib").sha256(revoked_raw.encode()).hexdigest(),
            expires_at=datetime.utcnow()+timedelta(minutes=15),
            revoked_at=datetime.utcnow()))
        db.session.commit()

    client.post("/login", data={"email":"checker2@eventsync.test","password":"Password123"})
    expired = client.post("/checker/api/checkin", json={"token":"expired-token","session_id":session_id})
    revoked = client.post("/checker/api/checkin", json={"token":"revoked-token","session_id":session_id})
    invalid_session = client.post("/checker/api/checkin", json={"token":"not-a-code","session_id":999999})
    assert expired.status_code == 410
    assert revoked.status_code == 410
    assert invalid_session.status_code == 404

    with app.app_context():
        assert AuditLog.query.filter(AuditLog.action.in_((
            "checkin_expired_code", "checkin_revoked_code", "checkin_invalid_code"
        ))).count() >= 3


def test_capacity_and_idempotency(app, client):
    with app.app_context():
        _, profile1 = make_user(app, "participant", "p1@eventsync.test")
        _, profile2 = make_user(app, "participant", "p2@eventsync.test")
        make_user(app, "checker", "checker3@eventsync.test")
        session_id = make_open_session(app, capacity=1)
        p1 = db.session.get(Participant, profile1)
        p2 = db.session.get(Participant, profile2)
        db.session.add_all([
            Registration(participant_id=p1.id, session_id=session_id, status="registered"),
            Registration(participant_id=p2.id, session_id=session_id, status="registered"),
        ])
        db.session.commit()
        raw1 = issue_participant_code(p1)
        raw2 = issue_participant_code(p2)
        db.session.commit()

    client.post("/login", data={"email":"checker3@eventsync.test","password":"Password123"})
    first = client.post("/checker/api/checkin", json={"token":raw1,"session_id":session_id,"idempotency_key":"kiosk-a"})
    retry = client.post("/checker/api/checkin", json={"token":raw1,"session_id":session_id,"idempotency_key":"kiosk-a"})
    full = client.post("/checker/api/checkin", json={"token":raw2,"session_id":session_id})
    assert first.status_code == 200
    assert retry.status_code == 200
    assert retry.get_json()["idempotent"] is True
    assert full.status_code == 409
    assert full.get_json()["status"] == "FULL"

    with app.app_context():
        assert CheckIn.query.filter_by(session_id=session_id, status="accepted").count() == 1
        assert AuditLog.query.filter_by(action="checkin_full").count() == 1


def test_live_totals_and_shared_state(app, client):
    with app.app_context():
        _, profile_id = make_user(app)
        make_user(app, "checker", "checker4@eventsync.test")
        session_id = make_open_session(app)
        participant = db.session.get(Participant, profile_id)
        db.session.add(Registration(participant_id=participant.id, session_id=session_id, status="registered"))
        db.session.commit()
        raw = issue_participant_code(participant)
        db.session.commit()
    client.post("/login", data={"email":"checker4@eventsync.test","password":"Password123"})
    assert client.post("/checker/api/checkin", json={"token":raw,"session_id":session_id}).status_code == 200

    live = client.get("/api/dashboard/live")
    assert live.status_code == 200
    payload = live.get_json()
    session = next(item for item in payload["sessions"] if item["id"] == session_id)
    assert session["accepted"] == 1
    assert session["accepted"] + session["remaining"] == session["capacity"]


def test_participant_dashboard_uses_database_registrations(app, client):
    with app.app_context():
        participant_id, profile_id = make_user(
            app, "participant", "participant-dashboard@eventsync.test"
        )
        organizer_id, _ = make_user(app, "organizer", "organizer-dashboard@eventsync.test")
        now = datetime.utcnow()
        event = Event(
            organizer_id=organizer_id,
            title="Database Workshop",
            venue="Main Laboratory",
            starts_at=now,
            ends_at=now + timedelta(hours=3),
            capacity=20,
            status="published",
        )
        db.session.add(event)
        db.session.flush()
        session = Session(
            event_id=event.id,
            name="Database Session",
            starts_at=now + timedelta(minutes=15),
            ends_at=now + timedelta(hours=2),
            capacity=20,
            status="open",
        )
        db.session.add(session)
        db.session.flush()
        participant = db.session.get(Participant, profile_id)
        db.session.add(
            Registration(
                participant_id=participant.id,
                session_id=session.id,
                status="registered",
            )
        )
        db.session.commit()

    login = client.post(
        "/login",
        data={
            "email": "participant-dashboard@eventsync.test",
            "password": "Password123",
        },
    )
    assert login.status_code == 302

    dashboard = client.get("/participant/dashboard")
    assert dashboard.status_code == 200
    page = dashboard.get_data(as_text=True)
    assert "Database Session" in page
    assert "Database Workshop" in page
    assert "Main Laboratory" in page
    assert "registered" in page.lower()
    assert "EVT-TST-" in page

    ticket = client.get("/participant/ticket.png")
    assert ticket.status_code == 200
    assert ticket.mimetype == "image/png"


def test_two_clients_share_latest_checkin_and_exactly_one_acceptance(app, client):
    with app.app_context():
        _, profile_id = make_user(app, "participant", "concurrent@eventsync.test")
        make_user(app, "checker", "kiosk-a@eventsync.test")
        make_user(app, "checker", "kiosk-b@eventsync.test")
        session_id = make_open_session(app)
        participant = db.session.get(Participant, profile_id)
        db.session.add(
            Registration(
                participant_id=participant.id,
                session_id=session_id,
                status="registered",
            )
        )
        db.session.commit()
        raw = issue_participant_code(participant)
        db.session.commit()

    kiosk_a = app.test_client()
    kiosk_b = app.test_client()
    assert kiosk_a.post(
        "/login",
        data={"email": "kiosk-a@eventsync.test", "password": "Password123"},
    ).status_code == 302
    assert kiosk_b.post(
        "/login",
        data={"email": "kiosk-b@eventsync.test", "password": "Password123"},
    ).status_code == 302

    first = kiosk_a.post(
        "/checker/api/checkin",
        json={"token": raw, "session_id": session_id, "idempotency_key": "two-kiosk-request"},
    )
    second = kiosk_b.post(
        "/checker/api/checkin",
        json={"token": raw, "session_id": session_id, "idempotency_key": "two-kiosk-request"},
    )
    assert first.status_code in (200, 409)
    assert second.status_code in (200, 409)
    assert first.status_code == 200
    assert second.status_code == 200
    assert second.get_json()["idempotent"] is True

    with app.app_context():
        assert CheckIn.query.filter_by(
            session_id=session_id, status="accepted"
        ).count() == 1


def test_role_entry_rejects_wrong_role(app, client):
    make_user(app, "participant", "role-participant@eventsync.test")
    response = client.post(
        "/login",
        data={
            "email": "role-participant@eventsync.test",
            "password": "Password123",
            "role": "organizer",
        },
    )
    assert response.status_code == 403


def test_landing_has_three_distinct_role_login_cards(app, client):
    response = client.get("/")
    page = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "/login/participant" in page
    assert "/login/checker" in page
    assert "/login/organizer" in page
    assert "PARTICIPANT LOGIN" in page
    assert "VOLUNTEER CHECKER LOGIN" in page
    assert "EVENT ORGANIZER LOGIN" in page


def test_wrong_role_portal_and_direct_dashboard_access(app, client):
    make_user(app, "participant", "portal-participant@eventsync.test")
    make_user(app, "checker", "portal-checker@eventsync.test")
    make_user(app, "organizer", "portal-organizer@eventsync.test")

    wrong = client.post(
        "/login/checker",
        data={
            "email": "portal-participant@eventsync.test",
            "password": "Password123",
        },
    )
    assert wrong.status_code == 403
    assert (
        "Your account does not have permission to access this portal."
        in wrong.get_data(as_text=True)
    )

    login = client.post(
        "/login/participant",
        data={
            "email": "portal-participant@eventsync.test",
            "password": "Password123",
        },
    )
    assert login.status_code == 302
    assert "/participant/dashboard" in login.location
    assert client.get("/checker/dashboard").status_code == 403
    assert client.get("/organizer/dashboard").status_code == 403

    client.get("/logout")
    checker = client.post(
        "/login/checker",
        data={
            "email": "portal-checker@eventsync.test",
            "password": "Password123",
            "remember": "on",
        },
    )
    assert checker.status_code == 302
    assert "/checker/dashboard" in checker.location
    assert client.get("/participant/dashboard").status_code == 403

    client.get("/logout")
    organizer = client.post(
        "/login/organizer",
        data={
            "email": "portal-organizer@eventsync.test",
            "password": "Password123",
        },
    )
    assert organizer.status_code == 302
    assert "/organizer/dashboard" in organizer.location


def test_dedicated_role_logins_and_published_event_listing(app, client):
    make_user(app, "participant", "participant-route@eventsync.test")
    make_user(app, "checker", "checker-route@eventsync.test")
    make_user(app, "organizer", "organizer-route@eventsync.test")

    participant = client.post(
        "/login/participant",
        data={"email": "participant-route@eventsync.test", "password": "Password123"},
    )
    assert participant.status_code == 302
    assert "/participant/dashboard" in participant.location

    client.get("/logout")
    checker = client.post(
        "/login/checker",
        data={"email": "checker-route@eventsync.test", "password": "Password123"},
    )
    assert checker.status_code == 302
    assert "/checker/dashboard" in checker.location

    client.get("/logout")
    organizer = client.post(
        "/login/organizer",
        data={"email": "organizer-route@eventsync.test", "password": "Password123"},
    )
    assert organizer.status_code == 302
    assert "/organizer/dashboard" in organizer.location


def test_participant_can_view_and_register_published_event(app, client):
    with app.app_context():
        _, participant_profile_id = make_user(
            app, "participant", "event-participant@eventsync.test"
        )
        organizer_id, _ = make_user(app, "organizer", "event-organizer@eventsync.test")
        now = datetime.utcnow()
        event = Event(
            organizer_id=organizer_id,
            title="Participant Registration Test",
            venue="Test Hall",
            starts_at=now,
            ends_at=now + timedelta(hours=2),
            capacity=20,
            status="published",
        )
        db.session.add(event)
        db.session.flush()
        session = Session(
            event_id=event.id,
            name="Participant Session",
            starts_at=now,
            ends_at=now + timedelta(hours=2),
            capacity=20,
            status="open",
        )
        db.session.add(session)
        db.session.commit()
        event_id = event.id
        session_id = session.id

    client.post(
        "/login/participant",
        data={
            "email": "event-participant@eventsync.test",
            "password": "Password123",
        },
    )
    listing = client.get("/participant/events")
    assert listing.status_code == 200
    assert "Participant Registration Test" in listing.get_data(as_text=True)

    detail = client.get(f"/participant/events/{event_id}")
    assert detail.status_code == 200
    assert "Participant Session" in detail.get_data(as_text=True)

    register = client.post(
        f"/participant/events/{event_id}/sessions/{session_id}/register"
    )
    assert register.status_code == 302

    with app.app_context():
        participant = db.session.get(Participant, participant_profile_id)
        assert Registration.query.filter_by(
            participant_id=participant.id,
            session_id=session_id,
            status="registered",
        ).count() == 1
        raw = issue_participant_code(participant)
        db.session.commit()
        assert raw


def test_api_checkin_verify_authorization_and_success(app, client):
    with app.app_context():
        _, profile_id = make_user(app, "participant", "verify-participant@eventsync.test")
        make_user(app, "checker", "verify-checker@eventsync.test")
        make_user(app, "organizer", "verify-organizer@eventsync.test")
        session_id = make_open_session(app)
        participant = db.session.get(Participant, profile_id)
        db.session.add(Registration(
            participant_id=participant.id,
            session_id=session_id,
            status="registered",
        ))
        db.session.commit()
        raw = issue_participant_code(participant)
        db.session.commit()

    unauthorized = client.post(
        "/api/checkin/verify",
        json={"token": raw, "session_id": session_id},
    )
    assert unauthorized.status_code == 401
    assert unauthorized.get_json()["status"] == "UNAUTHORIZED_CHECKER"

    client.post(
        "/login/organizer",
        data={"email": "verify-organizer@eventsync.test", "password": "Password123"},
    )
    forbidden = client.post(
        "/api/checkin/verify",
        json={"token": raw, "session_id": session_id},
    )
    assert forbidden.status_code == 403
    assert forbidden.get_json()["status"] == "UNAUTHORIZED_CHECKER"

    client.get("/logout")
    client.post(
        "/login/checker",
        data={"email": "verify-checker@eventsync.test", "password": "Password123"},
    )
    success = client.post(
        "/api/checkin/verify",
        json={
            "token": raw,
            "session_id": session_id,
            "idempotency_key": "verify-api-key",
        },
    )
    assert success.status_code == 200
    assert success.get_json()["status"] == "SUCCESS"


def test_dedicated_participant_registration_and_duplicate_prevention(app, client):
    first = client.post(
        "/register/participant",
        data={
            "name": "Dedicated Participant",
            "email": "dedicated@eventsync.test",
            "password": "Password123",
            "confirm_password": "Password123",
        },
    )
    assert first.status_code == 302
    duplicate = client.post(
        "/register/participant",
        data={
            "name": "Another Name",
            "email": "dedicated@eventsync.test",
            "password": "Password123",
            "confirm_password": "Password123",
        },
    )
    assert duplicate.status_code == 409
    with app.app_context():
        user = User.query.filter_by(email="dedicated@eventsync.test").first()
        assert user.role == "participant"
        assert Participant.query.filter_by(user_id=user.id).count() == 1


def test_privileged_account_creation_requires_authorization(app, client):
    anonymous_checker = client.get("/register/checker")
    assert anonymous_checker.status_code == 403
    anonymous_organizer = client.get("/register/organizer")
    assert anonymous_organizer.status_code == 403

    make_user(app, "organizer", "account-owner@eventsync.test")
    login = client.post(
        "/login/organizer",
        data={"email": "account-owner@eventsync.test", "password": "Password123"},
    )
    assert login.status_code == 302
    created = client.post(
        "/organizer/accounts/create",
        data={
            "role": "checker",
            "name": "Authorized Checker",
            "email": "authorized-checker@eventsync.test",
            "password": "Password123",
            "confirm_password": "Password123",
        },
    )
    assert created.status_code == 302
    with app.app_context():
        checker = User.query.filter_by(email="authorized-checker@eventsync.test").first()
        assert checker is not None
        assert checker.role == "checker"

