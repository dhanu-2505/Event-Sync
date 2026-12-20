from datetime import datetime
from flask import Blueprint, jsonify, request
from flask_login import login_required, current_user
from app.extensions import db
from app.models import Event, Session, Participant, Registration, CheckIn, Capacity, AuditLog
from app.services import roles_required

api_bp = Blueprint("api", __name__, url_prefix="/api")


@api_bp.route("/auth/logout", methods=["POST"])
@login_required
def api_logout():
    return jsonify({"status": "ok"}), 200


@api_bp.route("/events")
@login_required
def events():
    search = request.args.get("q", "").strip()
    if current_user.role == "organizer":
        items = Event.query.filter_by(organizer_id=current_user.id).all()
    else:
        items = Event.query.filter_by(status="published").all()
    if search:
        items = [item for item in items if search.lower() in item.title.lower() or search.lower() in item.venue.lower()]
    return jsonify([{"id": item.id, "title": item.title, "venue": item.venue,
                     "starts_at": item.starts_at.isoformat(), "status": item.status} for item in items])


@api_bp.route("/events", methods=["POST"])
@login_required
@roles_required("organizer")
def event_create_api():
    data = request.get_json(silent=True) or {}
    required = ("title", "venue", "starts_at", "ends_at", "capacity")
    if any(field not in data for field in required):
        return jsonify({"status": "error", "message": "Missing required fields"}), 400
    try:
        starts_at = datetime.fromisoformat(data["starts_at"])
        ends_at = datetime.fromisoformat(data["ends_at"])
        capacity_limit = int(data["capacity"])
        if ends_at <= starts_at or capacity_limit < 1:
            raise ValueError
        event = Event(organizer_id=current_user.id, title=data["title"].strip(), venue=data["venue"].strip(),
                      description=data.get("description"), starts_at=datetime.fromisoformat(data["starts_at"]),
                      ends_at=ends_at, capacity=capacity_limit,
                      status=data.get("status", "draft"))
        db.session.add(event)
        db.session.flush()
        db.session.add(Capacity(event_id=event.id, capacity_limit=capacity_limit))
        db.session.commit()
        return jsonify({"status": "ok", "id": event.id}), 201
    except (ValueError, TypeError):
        db.session.rollback()
        return jsonify({"status": "error", "message": "Invalid event data"}), 400


@api_bp.route("/sessions")
@login_required
def sessions():
    search = request.args.get("q", "").strip()
    status = request.args.get("status", "").strip()
    query = Session.query
    if current_user.role == "organizer":
        event_ids = [event.id for event in Event.query.filter_by(organizer_id=current_user.id).all()]
        query = query.filter(Session.event_id.in_(event_ids)) if event_ids else query.filter(db.false())
    elif current_user.role == "participant":
        participant = Participant.query.filter_by(user_id=current_user.id).first()
        session_ids = [reg.session_id for reg in participant.registrations] if participant else []
        query = query.filter(Session.id.in_(session_ids)) if session_ids else query.filter(db.false())
    elif current_user.role == "checker":
        query = query.filter_by(status="open")
    if status:
        query = query.filter_by(status=status)
    if search:
        query = query.filter(Session.name.ilike(f"%{search}%"))
    items = query.order_by(Session.starts_at).all()
    return jsonify([{"id": item.id, "event_id": item.event_id, "name": item.name,
                     "capacity": item.capacity, "status": item.status,
                     "starts_at": item.starts_at.isoformat(), "ends_at": item.ends_at.isoformat()}
                    for item in items])


@api_bp.route("/sessions", methods=["POST"])
@login_required
@roles_required("organizer")
def session_create_api():
    data = request.get_json(silent=True) or {}
    if not all(field in data for field in ("event_id", "name", "starts_at", "ends_at", "capacity")):
        return jsonify({"status": "error", "message": "Missing required fields"}), 400
    event = db.session.get(Event, data["event_id"])
    if not event or event.organizer_id != current_user.id:
        return jsonify({"status": "error", "message": "Event not found"}), 404
    try:
        starts_at = datetime.fromisoformat(data["starts_at"])
        ends_at = datetime.fromisoformat(data["ends_at"])
        capacity_limit = int(data["capacity"])
        if ends_at <= starts_at or capacity_limit < 1:
            raise ValueError
        if starts_at < event.starts_at or ends_at > event.ends_at:
            return jsonify({"status": "error", "message": "Session must be within the event"}), 400
        session = Session(event_id=event.id, name=data["name"],
                          starts_at=starts_at, ends_at=ends_at,
                          capacity=capacity_limit, status=data.get("status", "draft"))
        db.session.add(session)
        db.session.flush()
        db.session.add(Capacity(session_id=session.id, capacity_limit=capacity_limit))
        db.session.commit()
        return jsonify({"status": "ok", "id": session.id}), 201
    except (ValueError, TypeError):
        db.session.rollback()
        return jsonify({"status": "error", "message": "Invalid session data"}), 400


@api_bp.route("/participants")
@login_required
@roles_required("organizer")
def participants():
    items = Participant.query.all()
    return jsonify([{"id": item.id, "participant_code": item.participant_code,
                     "name": item.user.name, "email": item.user.email} for item in items])


@api_bp.route("/registrations", methods=["POST"])
@login_required
@roles_required("participant")
def register_session():
    data = request.get_json(silent=True) or {}
    participant = Participant.query.filter_by(user_id=current_user.id).first_or_404()
    session = db.session.get(Session, data.get("session_id"))
    if not session:
        return jsonify({"status": "error", "message": "Session not found"}), 404
    if session.event.status != "published":
        return jsonify({"status":"error","message":"Event is not published"}),409
    if session.status != "open":
        return jsonify({"status": "error", "message": "Session is not open"}), 409
    existing = Registration.query.filter_by(participant_id=participant.id, session_id=session.id).first()
    if existing and existing.status == "registered":
        return jsonify({"status": "error", "message": "Already registered"}), 409
    registered = Registration.query.filter_by(
        session_id=session.id, status="registered"
    ).count()
    registration_status = "registered"
    if registered >= session.capacity:
        from app.models import Waitlist
        position = Waitlist.query.filter_by(session_id=session.id, status="waiting").count() + 1
        db.session.add(Waitlist(participant_id=participant.id, session_id=session.id, position=position))
        db.session.commit()
        return jsonify({"status": "waitlisted", "position": position}), 201
    if existing:
        existing.status = registration_status
        db.session.add(existing)
    else:
        registration = Registration(participant_id=participant.id, session_id=session.id, status=registration_status)
        db.session.add(registration)
    db.session.commit()
    return jsonify({"status": "registered"}), 201


@api_bp.route("/dashboard/live")
@login_required
def dashboard_live():
    if current_user.role == "organizer":
        event_ids = [event.id for event in Event.query.filter_by(organizer_id=current_user.id).all()]
        sessions = Session.query.filter(Session.event_id.in_(event_ids)).all() if event_ids else []
    elif current_user.role == "checker":
        sessions = Session.query.filter_by(status="open").all()
    else:
        participant = Participant.query.filter_by(user_id=current_user.id).first()
        session_ids = [reg.session_id for reg in participant.registrations] if participant else []
        sessions = Session.query.filter(Session.id.in_(session_ids)).all() if session_ids else []
    data = []
    for session in sessions:
        accepted = CheckIn.query.filter_by(session_id=session.id, status="accepted").count()
        registered = Registration.query.filter_by(session_id=session.id, status="registered").count()
        data.append({"id": session.id, "name": session.name, "capacity": session.capacity,
                     "accepted": accepted, "registered": registered,
                     "remaining": max(session.capacity - accepted, 0),
                     "event_id": session.event_id})
    return jsonify({"status": "ok", "timestamp": datetime.utcnow().isoformat() + "Z", "sessions": data})


@api_bp.route("/dashboard/stats")
@login_required
def dashboard_stats():
    response = dashboard_live()
    payload = response.get_json()
    accepted = sum(session["accepted"] for session in payload["sessions"])
    capacity = sum(session["capacity"] for session in payload["sessions"])
    return jsonify({"status": "ok", "timestamp": payload["timestamp"], "accepted": accepted,
                    "capacity": capacity, "remaining": max(capacity-accepted, 0),
                    "attendance_percentage": round((accepted/capacity*100) if capacity else 0, 1)})


@api_bp.route("/checkin/history")
@login_required
@roles_required("organizer", "checker")
def checkin_history():
    items = CheckIn.query.order_by(CheckIn.checked_at.desc()).limit(100).all()
    return jsonify([{"id": item.id, "participant": item.participant.user.name,
                     "session": item.session.name, "status": item.status,
                     "checked_at": item.checked_at.isoformat()} for item in items])


@api_bp.route("/checkin/verify", methods=["POST"])
def checkin_verify():
    if not current_user.is_authenticated:
        return jsonify({"status":"UNAUTHORIZED_CHECKER","message":"Authentication Required"}),401
    if current_user.role != "checker":
        return jsonify({"status":"UNAUTHORIZED_CHECKER","message":"Checker Authorization Required"}),403
    data = request.get_json(silent=True) or {}
    token = str(data.get("token") or data.get("code") or "").strip()
    try:
        session_id = int(data.get("session_id"))
    except (TypeError, ValueError):
        from app.services.checkin_service import reject
        return reject(
            current_user.id,
            "INVALID",
            "Invalid Session",
            400,
            "checkin_invalid_session",
            entity_type="session",
            details={"session_id": data.get("session_id")},
        )

    from app.services.checkin_service import verify_checkin
    idempotency_key = str(data.get("idempotency_key", "")).strip() or None
    event_id = data.get("event_id")
    try:
        event_id = int(event_id) if event_id is not None else None
    except (TypeError, ValueError):
        event_id = None
        return jsonify({"status":"INVALID","message":"Invalid Event"}),400
    return jsonify_result(*verify_checkin(
        token,
        session_id,
        current_user.id,
        idempotency_key,
        event_id,
    ))


def jsonify_result(result, status):
    return jsonify(result), status


@api_bp.route("/reports/attendance")
@login_required
@roles_required("organizer")
def attendance_report():
    events = Event.query.filter_by(organizer_id=current_user.id).all()
    event_ids = [event.id for event in events]
    sessions = Session.query.filter(Session.event_id.in_(event_ids)).all() if event_ids else []
    return jsonify([{"id": session.id, "name": session.name, "capacity": session.capacity,
                     "accepted": CheckIn.query.filter_by(session_id=session.id, status="accepted").count(),
                     "remaining": max(session.capacity - CheckIn.query.filter_by(session_id=session.id, status="accepted").count(), 0)}
                    for session in sessions])


@api_bp.route("/reports/export")
@login_required
@roles_required("organizer")
def report_export():
    from flask import Response
    import csv
    import io
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Session", "Accepted", "Capacity", "Remaining"])
    event_ids = [event.id for event in Event.query.filter_by(organizer_id=current_user.id).all()]
    sessions = Session.query.filter(Session.event_id.in_(event_ids)).all() if event_ids else []
    for session in sessions:
        accepted = CheckIn.query.filter_by(session_id=session.id, status="accepted").count()
        writer.writerow([session.name, accepted, session.capacity, max(session.capacity-accepted, 0)])
    return Response(output.getvalue(), mimetype="text/csv",
                     headers={"Content-Disposition": "attachment;filename=eventsync-attendance.csv"})


@api_bp.route("/audit")
@login_required
@roles_required("organizer")
def audit_api():
    action = request.args.get("action", "").strip()
    query = AuditLog.query
    if action:
        query = query.filter(AuditLog.action.ilike(f"%{action}%"))
    entries = query.order_by(AuditLog.created_at.desc()).limit(200).all()
    return jsonify([
        {
            "id": entry.id,
            "actor_id": entry.actor_id,
            "action": entry.action,
            "entity_type": entry.entity_type,
            "entity_id": entry.entity_id,
            "details": entry.details,
            "ip_address": entry.ip_address,
            "created_at": entry.created_at.isoformat() + "Z",
        }
        for entry in entries
    ])
