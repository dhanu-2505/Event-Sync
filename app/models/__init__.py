from datetime import datetime, timezone
from secrets import token_urlsafe
from flask_login import UserMixin
from sqlalchemy import UniqueConstraint, Index, CheckConstraint
from app.extensions import db, login_manager


class TimestampMixin:
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc),
                           onupdate=lambda: datetime.now(timezone.utc), nullable=False)


class User(UserMixin, TimestampMixin, db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(180), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.Enum("organizer", "checker", "participant", name="user_roles"), nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


class Event(TimestampMixin, db.Model):
    __tablename__ = "events"
    id = db.Column(db.Integer, primary_key=True)
    organizer_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    title = db.Column(db.String(180), nullable=False)
    description = db.Column(db.Text)
    venue = db.Column(db.String(180), nullable=False)
    starts_at = db.Column(db.DateTime, nullable=False)
    ends_at = db.Column(db.DateTime, nullable=False)
    capacity = db.Column(db.Integer, nullable=False, default=100)
    status = db.Column(db.Enum("draft", "published", "archived", name="event_status"), default="draft", nullable=False)
    banner_url = db.Column(db.String(255))
    organizer = db.relationship("User", backref="managed_events")

    __table_args__ = (
        CheckConstraint("capacity >= 1", name="ck_events_capacity_positive"),
        CheckConstraint("ends_at > starts_at", name="ck_events_time_valid"),
    )


class Session(TimestampMixin, db.Model):
    __tablename__ = "sessions"
    id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(db.Integer, db.ForeignKey("events.id", ondelete="CASCADE"), nullable=False)
    name = db.Column(db.String(180), nullable=False)
    starts_at = db.Column(db.DateTime, nullable=False)
    ends_at = db.Column(db.DateTime, nullable=False)
    capacity = db.Column(db.Integer, nullable=False)
    status = db.Column(db.Enum("draft", "open", "closed", "cancelled", name="session_status"), default="draft", nullable=False)
    checkin_opens_at = db.Column(db.DateTime, nullable=True)
    checkin_closes_at = db.Column(db.DateTime, nullable=True)
    event = db.relationship("Event", backref=db.backref("sessions", cascade="all, delete-orphan"))

    __table_args__ = (
        CheckConstraint("capacity >= 1", name="ck_sessions_capacity_positive"),
        CheckConstraint("ends_at > starts_at", name="ck_sessions_time_valid"),
    )


class Capacity(TimestampMixin, db.Model):
    __tablename__ = "capacities"
    id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(db.Integer, db.ForeignKey("events.id", ondelete="CASCADE"))
    session_id = db.Column(db.Integer, db.ForeignKey("sessions.id", ondelete="CASCADE"))
    capacity_limit = db.Column(db.Integer, nullable=False)
    event = db.relationship("Event", backref=db.backref("capacity_records", cascade="all, delete-orphan"))
    session = db.relationship("Session", backref=db.backref("capacity_records", cascade="all, delete-orphan"))

    __table_args__ = (
        CheckConstraint("capacity_limit >= 1", name="ck_capacity_limit_positive"),
        CheckConstraint("(event_id IS NULL) <> (session_id IS NULL)", name="ck_capacity_exactly_one_owner"),
        UniqueConstraint("event_id", name="uq_capacity_event"),
        UniqueConstraint("session_id", name="uq_capacity_session"),
    )


class Participant(TimestampMixin, db.Model):
    __tablename__ = "participants"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True)
    participant_code = db.Column(db.String(32), unique=True, nullable=False, index=True)
    phone = db.Column(db.String(30))
    organization = db.Column(db.String(180))
    user = db.relationship("User", backref=db.backref("participant_profile", uselist=False))

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        if not self.participant_code:
            self.participant_code = "EVT-" + token_urlsafe(10).upper()


class Registration(TimestampMixin, db.Model):
    __tablename__ = "registrations"
    id = db.Column(db.Integer, primary_key=True)
    participant_id = db.Column(db.Integer, db.ForeignKey("participants.id", ondelete="CASCADE"), nullable=False)
    session_id = db.Column(db.Integer, db.ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False)
    status = db.Column(db.Enum("registered", "waitlisted", "cancelled", name="registration_status"), default="registered", nullable=False)
    participant = db.relationship("Participant", backref="registrations")
    session = db.relationship("Session", backref="registrations")
    __table_args__ = (UniqueConstraint("participant_id", "session_id", name="uq_registration_participant_session"),)


class ParticipantCode(TimestampMixin, db.Model):
    __tablename__ = "participant_codes"
    id = db.Column(db.Integer, primary_key=True)
    participant_id = db.Column(db.Integer, db.ForeignKey("participants.id", ondelete="CASCADE"), nullable=False)
    token_hash = db.Column(db.String(64), unique=True, nullable=False, index=True)
    expires_at = db.Column(db.DateTime, nullable=False)
    revoked_at = db.Column(db.DateTime)
    participant = db.relationship("Participant", backref="codes")
    registration_id = db.Column(db.Integer, db.ForeignKey("registrations.id", ondelete="CASCADE"), nullable=True)
    session_id = db.Column(db.Integer, db.ForeignKey("sessions.id", ondelete="CASCADE"), nullable=True)


class CheckIn(TimestampMixin, db.Model):
    __tablename__ = "checkins"
    id = db.Column(db.Integer, primary_key=True)
    participant_id = db.Column(db.Integer, db.ForeignKey("participants.id", ondelete="CASCADE"), nullable=False)
    session_id = db.Column(db.Integer, db.ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False)
    checker_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    status = db.Column(db.Enum("accepted", "duplicate", "invalid", "expired", "full", name="checkin_status"), default="accepted", nullable=False)
    checked_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    idempotency_key = db.Column(db.String(128), nullable=True, unique=True, index=True)
    participant = db.relationship("Participant", backref="checkins")
    session = db.relationship("Session", backref="checkins")
    checker = db.relationship("User")
    __table_args__ = (
        UniqueConstraint("participant_id", "session_id", name="uq_accepted_checkin"),
        Index("ix_checkins_session_status", "session_id", "status"),
    )


class AuditLog(TimestampMixin, db.Model):
    __tablename__ = "audit_logs"
    id = db.Column(db.Integer, primary_key=True)
    actor_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    action = db.Column(db.String(80), nullable=False, index=True)
    entity_type = db.Column(db.String(80), nullable=False)
    entity_id = db.Column(db.Integer)
    details = db.Column(db.JSON)
    ip_address = db.Column(db.String(45))


class Waitlist(TimestampMixin, db.Model):
    __tablename__ = "waitlists"
    id = db.Column(db.Integer, primary_key=True)
    participant_id = db.Column(db.Integer, db.ForeignKey("participants.id", ondelete="CASCADE"), nullable=False)
    session_id = db.Column(db.Integer, db.ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False)
    position = db.Column(db.Integer, nullable=False)
    status = db.Column(db.Enum("waiting", "promoted", "cancelled", name="waitlist_status"), default="waiting", nullable=False)
    participant = db.relationship("Participant")
    session = db.relationship("Session")
    __table_args__ = (UniqueConstraint("participant_id", "session_id", name="uq_waitlist_participant_session"),)


class PasswordResetToken(TimestampMixin, db.Model):
    __tablename__ = "password_reset_tokens"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    token_hash = db.Column(db.String(64), unique=True, nullable=False, index=True)
    expires_at = db.Column(db.DateTime, nullable=False)
    used_at = db.Column(db.DateTime)
