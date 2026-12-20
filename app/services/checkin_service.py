from datetime import datetime, timedelta, timezone
from hashlib import sha256
from secrets import token_urlsafe
from sqlalchemy.exc import IntegrityError
from app.extensions import db
from flask import request, has_request_context, current_app
from app.models import ParticipantCode, Participant, Registration, CheckIn, AuditLog, Session
from zoneinfo import ZoneInfo


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


KOLKATA = ZoneInfo("Asia/Kolkata")


def kolkata_naive(value):
    if value.tzinfo is None:
        return value
    return value.astimezone(KOLKATA).replace(tzinfo=None)


def utc_aware(value):
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def session_checkin_window(session):
    if session.checkin_opens_at and session.checkin_closes_at:
        opens = session.checkin_opens_at
        closes = session.checkin_closes_at
    else:
        opens = session.starts_at - timedelta(minutes=30)
        closes = session.ends_at + timedelta(minutes=30)
    return utc_aware(opens), utc_aware(closes)


def session_is_in_checkin_window(session, now=None):
    now = now or datetime.now(timezone.utc)
    if session.checkin_opens_at and session.checkin_closes_at:
        opens = session.checkin_opens_at
        closes = session.checkin_closes_at
    else:
        opens = session.starts_at - timedelta(minutes=30)
        closes = session.ends_at + timedelta(minutes=30)

    utc_opens = utc_aware(opens)
    utc_closes = utc_aware(closes)
    utc_open = utc_opens <= now <= utc_closes

    india_opens = opens.replace(tzinfo=KOLKATA).astimezone(timezone.utc) if opens.tzinfo is None else opens.astimezone(timezone.utc)
    india_closes = closes.replace(tzinfo=KOLKATA).astimezone(timezone.utc) if closes.tzinfo is None else closes.astimezone(timezone.utc)
    india_open = india_opens <= now <= india_closes
    return utc_open or india_open


def audit(actor_id, action, entity_type, entity_id=None, details=None):
    db.session.add(AuditLog(
        actor_id=actor_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        details={
            **(details or {}),
            "previous_state": (details or {}).get("previous_state"),
            "new_state": (details or {}).get("new_state"),
            "result": (details or {}).get("result", "rejected" if action.startswith("checkin_") and action != "checkin_success" else "accepted"),
        },
        ip_address=request.remote_addr if has_request_context() else None,
    ))


def reject(actor_id, status, message, http_status, action, entity_type="checkin",
           entity_id=None, details=None):
    if has_request_context():
        current_app.logger.info(
            "Check-in rejected status=%s action=%s checker_id=%s",
            status,
            action,
            actor_id,
        )
    audit(actor_id, action, entity_type, entity_id, details)
    db.session.commit()
    return {"status": status, "message": message}, http_status


def issue_participant_code(participant, expires_at=None, registration=None):
    raw = token_urlsafe(32)
    if registration:
        existing_codes = ParticipantCode.query.filter_by(
            participant_id=participant.id,
            registration_id=registration.id,
            revoked_at=None,
        ).all()
        for existing in existing_codes:
            existing.revoked_at = utcnow()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    expires = expires_at or (now + timedelta(minutes=15))
    code = ParticipantCode(
        participant_id=participant.id,
        token_hash=sha256(raw.encode()).hexdigest(),
        expires_at=expires,
        registration_id=registration.id if registration else None,
        session_id=registration.session_id if registration else None,
    )
    db.session.add(code)
    db.session.flush()
    return raw


def verify_checkin(raw_token, session_id, checker_id, idempotency_key=None, event_id=None):
    normalized_token = (raw_token or "").strip()
    if normalized_token.startswith("{"):
        try:
            import json
            payload = json.loads(normalized_token)
            normalized_token = str(payload.get("token") or payload.get("code") or "").strip()
        except (json.JSONDecodeError, AttributeError):
            normalized_token = ""
    token_hash = sha256(normalized_token.encode()).hexdigest()
    code = ParticipantCode.query.filter_by(token_hash=token_hash).first()
    if not code:
        if has_request_context():
            current_app.logger.info("Check-in token lookup failed fingerprint=%s", token_hash[:8])
        return reject(checker_id, "INVALID_TOKEN", "Invalid QR Token", 404,
                      "checkin_invalid_code", details={"token_hash": token_hash})
    if has_request_context():
        current_app.logger.info(
            "Check-in token lookup succeeded participant_id=%s",
            code.participant_id,
        )
    if code.revoked_at:
        return reject(checker_id, "TOKEN_REVOKED", "QR Ticket Revoked", 410,
                      "checkin_revoked_code", details={"participant_id": code.participant_id})
    now = datetime.now(timezone.utc)
    expires_at = utc_aware(code.expires_at)
    if expires_at < now:
        return reject(checker_id, "TOKEN_EXPIRED", "QR Ticket Expired", 410,
                      "checkin_expired_code", details={"participant_id": code.participant_id})

    session = db.session.query(Session).filter(Session.id == session_id).with_for_update().first()
    if not session:
        return reject(checker_id, "INVALID", "Invalid Session", 404,
                      "checkin_invalid_session", details={"session_id": session_id})
    if event_id is not None and session.event_id != event_id:
        return reject(checker_id, "SESSION_MISMATCH", "Session Does Not Belong To Event", 400,
                      "checkin_invalid_event_session",
                      entity_type="session", entity_id=session.id,
                      details={"event_id": event_id, "session_id": session_id})
    if session.status != "open" or session.event.status != "published":
        return reject(checker_id, "SESSION_CLOSED", "Session or Event Is Closed", 409,
                      "checkin_session_closed",
                      entity_type="session", entity_id=session.id)
    if not session_is_in_checkin_window(session, now):
        return reject(checker_id, "SESSION_NOT_OPEN", "Check-In Window Closed", 410,
                      "checkin_window_closed", entity_type="session", entity_id=session.id)

    if code.session_id is not None and code.session_id != session.id:
        return reject(checker_id, "SESSION_MISMATCH", "QR Ticket Is For A Different Session", 409,
                      "checkin_ticket_session_mismatch",
                      entity_type="session", entity_id=session.id,
                      details={"ticket_session_id": code.session_id, "selected_session_id": session.id})

    participant = db.session.get(Participant, code.participant_id)
    registration = Registration.query.filter_by(
        participant_id=participant.id, session_id=session.id, status="registered"
    ).first()
    if not registration:
        if has_request_context():
            current_app.logger.info("Check-in registration lookup failed participant_id=%s session_id=%s", participant.id, session.id)
        return reject(checker_id, "REGISTRATION_NOT_FOUND", "Participant Not Registered", 403,
                      "checkin_not_registered", entity_type="session", entity_id=session.id,
                      details={"participant_id": participant.id})

    if idempotency_key:
        existing_key = CheckIn.query.filter_by(idempotency_key=idempotency_key).first()
        if (existing_key and existing_key.status == "accepted"
                and existing_key.participant_id == participant.id
                and existing_key.session_id == session.id):
            return {"status": "SUCCESS", "message": "Check-in Successful",
                    "participant": participant.user.name, "idempotent": True}, 200

    existing = CheckIn.query.filter_by(participant_id=participant.id, session_id=session.id).first()
    if existing:
        return reject(checker_id, "ALREADY_CHECKED_IN", "Already Checked In", 409,
                      "checkin_duplicate", entity_type="checkin", entity_id=existing.id,
                      details={"participant_id": participant.id, "session_id": session.id})

    accepted_count = CheckIn.query.filter_by(session_id=session.id, status="accepted").count()
    if accepted_count >= session.capacity:
        return reject(checker_id, "FULL", "Session Capacity Reached", 409,
                      "checkin_full", entity_type="session", entity_id=session.id,
                      details={"participant_id": participant.id, "capacity": session.capacity})

    try:
        db.session.begin_nested()
        checkin = CheckIn(participant_id=participant.id, session_id=session.id,
                          checker_id=checker_id, status="accepted",
                          idempotency_key=idempotency_key)
        db.session.add(checkin)
        db.session.flush()
        audit(checker_id, "checkin_success", "checkin", checkin.id,
              {"participant_id": participant.id, "session_id": session.id,
               "idempotency_key": idempotency_key})
        db.session.commit()
        if has_request_context():
            current_app.logger.info(
                "Check-in transaction succeeded participant_id=%s session_id=%s",
                participant.id,
                session.id,
            )
    except IntegrityError:
        db.session.rollback()
        existing = CheckIn.query.filter_by(participant_id=participant.id, session_id=session.id).first()
        if existing:
            return reject(checker_id, "ALREADY_CHECKED_IN", "Already Checked In", 409,
                          "checkin_duplicate", entity_type="checkin", entity_id=existing.id,
                          details={"participant_id": participant.id, "session_id": session.id})
        return reject(checker_id, "CONFLICT", "Check-in conflict; retry safely", 409,
                      "checkin_conflict", entity_type="session", entity_id=session.id,
                      details={"participant_id": participant.id})
    return {"status": "SUCCESS", "message": "Check-in Successful", "participant": participant.user.name}, 200
