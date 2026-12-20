from flask import Blueprint, render_template, abort, Response, flash, redirect, url_for
from flask_login import login_required, current_user
from app.extensions import db
from app.models import Participant, Registration, Session, Event, CheckIn, AuditLog
from app.services import roles_required
from app.services.checkin_service import (
    session_checkin_window,
    session_is_in_checkin_window,
    utcnow,
    issue_participant_code,
)
from datetime import datetime, timedelta, timezone
from sqlalchemy.exc import IntegrityError
from io import BytesIO
import qrcode

participant_bp = Blueprint("participant", __name__, url_prefix="/participant")


@participant_bp.route("/dashboard")
@login_required
@roles_required("participant")
def dashboard():
    participant = Participant.query.filter_by(user_id=current_user.id).first()
    if not participant:
        abort(403)
    registrations = (
        Registration.query
        .filter(
            Registration.participant_id == participant.id,
            Registration.status != "cancelled",
        )
        .join(Registration.session)
        .join(Session.event)
        .order_by(Session.starts_at.asc())
        .all()
    )
    now = datetime.utcnow()
    active = [r for r in registrations if r.status == "registered"]
    upcoming = [r for r in active if r.session.starts_at > now]
    completed = [r for r in active if r.session.ends_at < now]
    attended = CheckIn.query.filter_by(participant_id=participant.id, status="accepted").count()
    recent_activity = sorted(
        active,
        key=lambda r: r.created_at or datetime.min,
        reverse=True,
    )[:5]
    return render_template("participant/dashboard.html", participant=participant,
                           registrations=registrations, total_events=len({r.session.event_id for r in active}),
                           upcoming_count=len(upcoming), completed_count=len(completed),
                           attended_count=attended, recent_activity=recent_activity)


@participant_bp.route("/events")
@login_required
@roles_required("participant")
def events():
    participant = Participant.query.filter_by(user_id=current_user.id).first_or_404()
    items = Event.query.filter_by(status="published").order_by(Event.starts_at.asc()).all()
    registered_session_ids = {
        registration.session_id
        for registration in participant.registrations
        if registration.status == "registered"
    }
    return render_template(
        "participant/events.html",
        events=items,
        registered_session_ids=registered_session_ids,
    )


@participant_bp.route("/events/<int:event_id>")
@login_required
@roles_required("participant")
def event_detail(event_id):
    participant = Participant.query.filter_by(user_id=current_user.id).first_or_404()
    event = Event.query.filter_by(id=event_id, status="published").first_or_404()
    registrations = {
        registration.session_id: registration
        for registration in participant.registrations
        if registration.status == "registered"
    }
    return render_template(
        "participant/event_detail.html",
        event=event,
        participant=participant,
        registrations=registrations,
    )


@participant_bp.route("/events/<int:event_id>/sessions/<int:session_id>/register",
                      methods=["POST"])
@login_required
@roles_required("participant")
def register_session(event_id, session_id):
    participant = Participant.query.filter_by(user_id=current_user.id).first_or_404()
    event = Event.query.filter_by(id=event_id, status="published").first_or_404()
    session = Session.query.filter_by(id=session_id, event_id=event.id).with_for_update().first_or_404()

    if session.status != "open":
        flash("This session is not open for registration.", "error")
        return redirect(url_for("participant.event_detail", event_id=event.id)), 409

    existing = Registration.query.filter_by(
        participant_id=participant.id,
        session_id=session.id,
    ).first()
    if existing and existing.status == "registered":
        flash("You are already registered for this session.", "success")
        return redirect(url_for("participant.event_detail", event_id=event.id))

    registered_count = Registration.query.filter_by(
        session_id=session.id,
        status="registered",
    ).count()
    if registered_count >= session.capacity:
        flash("This session has reached maximum capacity.", "error")
        return redirect(url_for("participant.event_detail", event_id=event.id)), 409

    try:
        if existing:
            existing.status = "registered"
            db.session.add(existing)
            registration = existing
        else:
            registration = Registration(
                participant_id=participant.id,
                session_id=session.id,
                status="registered",
            )
            db.session.add(registration)
        db.session.flush()
        expires = utcnow() + timedelta(minutes=15)
        if session.checkin_closes_at:
            expires = min(expires, session.checkin_closes_at)
        issue_participant_code(participant, expires, registration)
        db.session.add(AuditLog(actor_id=current_user.id, action="participant_register",
                                entity_type="registration", entity_id=session.id,
                                details={"participant_id": participant.id, "session_id": session.id}))
        db.session.commit()
        flash("Session registration confirmed.", "success")
    except IntegrityError:
        db.session.rollback()
        flash("Registration conflict. Please retry.", "error")
        return redirect(url_for("participant.event_detail", event_id=event.id)), 409
    return redirect(url_for("participant.registrations"))


@participant_bp.route("/registrations")
@login_required
@roles_required("participant")
def registrations():
    participant = Participant.query.filter_by(user_id=current_user.id).first_or_404()
    items = (Registration.query.filter_by(participant_id=participant.id)
             .join(Registration.session)
             .join(Session.event)
             .order_by(Session.starts_at.asc()).all())
    now = datetime.utcnow()
    return render_template("participant/registrations.html",
                           participant=participant, registrations=items, now=now)


@participant_bp.route("/registrations/<int:registration_id>/cancel", methods=["POST"])
@login_required
@roles_required("participant")
def cancel_registration(registration_id):
    participant = Participant.query.filter_by(user_id=current_user.id).first_or_404()
    registration = Registration.query.filter_by(id=registration_id, participant_id=participant.id).first_or_404()
    if registration.status != "registered":
        flash("This registration is already cancelled.", "success")
        return redirect(url_for("participant.registrations"))
    if registration.session.status != "open" or registration.session.starts_at <= datetime.utcnow():
        flash("Cancellation is no longer permitted for this session.", "error")
        return redirect(url_for("participant.registrations")), 409
    registration.status = "cancelled"
    db.session.add(AuditLog(actor_id=current_user.id, action="registration_cancel",
                            entity_type="registration", entity_id=registration.id,
                            details={"session_id": registration.session_id}))
    db.session.commit()
    flash("Registration cancelled.", "success")
    return redirect(url_for("participant.registrations"))


@participant_bp.route("/tickets")
@login_required
@roles_required("participant")
def tickets():
    participant = Participant.query.filter_by(user_id=current_user.id).first_or_404()
    items = (Registration.query.filter_by(participant_id=participant.id, status="registered")
             .join(Registration.session)
             .join(Session.event)
             .order_by(Session.starts_at.asc()).all())
    return render_template("participant/tickets.html", participant=participant, registrations=items)


@participant_bp.route("/tickets/<int:registration_id>/refresh", methods=["POST"])
@login_required
@roles_required("participant")
def refresh_ticket(registration_id):
    participant = Participant.query.filter_by(user_id=current_user.id).first_or_404()
    registration = Registration.query.filter_by(
        id=registration_id,
        participant_id=participant.id,
        status="registered",
    ).first()
    if not registration:
        flash("No valid registered session ticket is available.", "error")
        return redirect(url_for("participant.registrations")), 403
    now = datetime.now(timezone.utc)
    opens, closes = session_checkin_window(registration.session)
    if not session_is_in_checkin_window(registration.session, now):
        flash("The session check-in window is closed.", "error")
        return redirect(url_for("participant.registrations")), 410
    expires = utcnow() + timedelta(minutes=15)
    expires = min(expires, closes.replace(tzinfo=None))
    issue_participant_code(participant, expires, registration)
    db.session.commit()
    flash("QR ticket refreshed. The previous ticket was revoked.", "success")
    return redirect(url_for("participant.tickets"))


@participant_bp.route("/tickets/<int:registration_id>/qr.png")
@login_required
@roles_required("participant")
def ticket_qr_for_registration(registration_id):
    participant = Participant.query.filter_by(user_id=current_user.id).first_or_404()
    registration = Registration.query.filter_by(
        id=registration_id, participant_id=participant.id, status="registered"
    ).first()
    if not registration:
        return Response("No valid session registration", status=403, mimetype="text/plain")
    now = datetime.now(timezone.utc)
    if not session_is_in_checkin_window(registration.session, now):
        return Response("Session check-in window is closed", status=410, mimetype="text/plain")
    opens, closes = session_checkin_window(registration.session)
    expires = utcnow() + timedelta(minutes=15)
    expires = min(expires, closes.replace(tzinfo=None))
    raw_token = issue_participant_code(participant, expires, registration)
    db.session.commit()
    image = qrcode.make(raw_token, box_size=8, border=4)
    output = BytesIO()
    image.save(output, format="PNG")
    response = Response(output.getvalue(), mimetype="image/png")
    response.headers["Cache-Control"] = "no-store, max-age=0"
    return response


@participant_bp.route("/ticket.png")
@login_required
@roles_required("participant")
def ticket_qr():
    participant = Participant.query.filter_by(user_id=current_user.id).first_or_404()
    active_registration = Registration.query.filter_by(
        participant_id=participant.id,
        status="registered",
    ).first()
    if not active_registration:
        return Response("No valid session registration", status=403, mimetype="text/plain")
    now = datetime.now(timezone.utc)
    if not session_is_in_checkin_window(active_registration.session, now):
        return Response("Session check-in window is closed", status=410, mimetype="text/plain")
    opens, closes = session_checkin_window(active_registration.session)
    expires = utcnow() + timedelta(minutes=15)
    expires = min(expires, closes.replace(tzinfo=None))
    raw_token = issue_participant_code(participant, expires, active_registration)
    db.session.commit()
    image = qrcode.make(raw_token, box_size=8, border=4)
    output = BytesIO()
    image.save(output, format="PNG")
    response = Response(output.getvalue(), mimetype="image/png")
    return response
