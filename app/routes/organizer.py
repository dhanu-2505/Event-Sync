from datetime import datetime
from flask import Blueprint, render_template, request, redirect, url_for, flash, Response
from flask_login import login_required, current_user
import csv
import io
from app.extensions import db
from app.models import Event, Session, Participant, Registration, CheckIn, AuditLog, Capacity, User
from app.services import roles_required
from werkzeug.security import generate_password_hash

organizer_bp = Blueprint("organizer", __name__, url_prefix="/organizer")


@organizer_bp.route("/dashboard")
@login_required
@roles_required("organizer")
def dashboard():
    events = Event.query.filter_by(organizer_id=current_user.id).all()
    event_ids = [event.id for event in events]
    sessions = Session.query.filter(Session.event_id.in_(event_ids)).all() if event_ids else []
    session_ids = [session.id for session in sessions]
    accepted = CheckIn.query.filter(CheckIn.session_id.in_(session_ids), CheckIn.status == "accepted").count() if session_ids else 0
    registrations = Registration.query.filter(
        Registration.session_id.in_(session_ids), Registration.status == "registered"
    ).count() if session_ids else 0
    capacity = sum(session.capacity for session in sessions)
    checkers = User.query.filter_by(role="checker", is_active=True).all()
    organizers = User.query.filter_by(role="organizer", is_active=True).all()
    return render_template("organizer/dashboard.html", events=events, sessions=sessions,
                           accepted=accepted, registrations=registrations, remaining=max(capacity-accepted, 0),
                           attendance_round=round((accepted/capacity*100) if capacity else 0, 1),
                           recent=CheckIn.query.filter(CheckIn.session_id.in_(session_ids)).order_by(CheckIn.checked_at.desc()).limit(8).all() if session_ids else [],
                           checkers=checkers, organizers=organizers)


@organizer_bp.route("/accounts/create", methods=["POST"])
@login_required
@roles_required("organizer")
def account_create():
    role = request.form.get("role", "").strip()
    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")
    confirm_password = request.form.get("confirm_password", "")
    if role not in ("checker", "organizer"):
        flash("Invalid privileged account role.", "error")
        return redirect(url_for("organizer.dashboard")), 400
    if len(name) < 2 or "@" not in email or len(password) < 8 or password != confirm_password:
        flash("Enter valid account details and matching passwords.", "error")
        return redirect(url_for("organizer.dashboard")), 400
    if User.query.filter_by(email=email).first():
        flash("An account with this email already exists.", "error")
        return redirect(url_for("organizer.dashboard")), 409
    user = User(name=name, email=email, password_hash=generate_password_hash(password),
                role=role, is_active=True)
    db.session.add(user)
    db.session.flush()
    db.session.add(AuditLog(actor_id=current_user.id, action="privileged_account_create",
                            entity_type="user", entity_id=user.id,
                            details={"role": role}))
    db.session.commit()
    flash(f"{role.capitalize()} account created successfully.", "success")
    return redirect(url_for("organizer.dashboard"))


@organizer_bp.route("/events")
@login_required
@roles_required("organizer")
def events():
    items = Event.query.filter_by(organizer_id=current_user.id).order_by(Event.starts_at.desc()).all()
    return render_template("organizer/events.html", events=items)


@organizer_bp.route("/events/create", methods=["GET", "POST"])
@login_required
@roles_required("organizer")
def event_create():
    if request.method == "POST":
        try:
            starts = datetime.strptime(request.form["starts_at"], "%Y-%m-%dT%H:%M")
            ends = datetime.strptime(request.form["ends_at"], "%Y-%m-%dT%H:%M")
            capacity_limit = int(request.form["capacity"])
            if ends <= starts or capacity_limit < 1:
                raise ValueError
            event = Event(organizer_id=current_user.id, title=request.form["title"].strip(),
                          description=request.form.get("description", "").strip(),
                          venue=request.form["venue"].strip(), starts_at=starts, ends_at=ends,
                          capacity=int(request.form["capacity"]), status=request.form.get("status", "draft"),
                          banner_url=request.form.get("banner_url", "").strip())
            db.session.add(event)
            db.session.flush()
            db.session.add(Capacity(event_id=event.id, capacity_limit=capacity_limit))
            db.session.add(AuditLog(actor_id=current_user.id, action="event_create", entity_type="event", entity_id=event.id))
            db.session.commit()
            flash("Event created successfully.", "success")
            return redirect(url_for("organizer.event_detail", event_id=event.id))
        except (ValueError, KeyError):
            db.session.rollback()
            flash("Please provide valid event details.", "error")
    return render_template("organizer/event_form.html", event=None)


@organizer_bp.route("/events/<int:event_id>")
@login_required
@roles_required("organizer")
def event_detail(event_id):
    event = Event.query.filter_by(id=event_id, organizer_id=current_user.id).first_or_404()
    return render_template("organizer/event_detail.html", event=event)


@organizer_bp.route("/events/<int:event_id>/edit", methods=["GET", "POST"])
@login_required
@roles_required("organizer")
def event_edit(event_id):
    event = Event.query.filter_by(id=event_id, organizer_id=current_user.id).first_or_404()
    if request.method == "POST":
        try:
            starts = datetime.strptime(request.form["starts_at"], "%Y-%m-%dT%H:%M")
            ends = datetime.strptime(request.form["ends_at"], "%Y-%m-%dT%H:%M")
            capacity_limit = int(request.form["capacity"])
            if ends <= starts or capacity_limit < 1:
                raise ValueError
        except (ValueError, KeyError):
            db.session.rollback()
            flash("Please provide valid event details.", "error")
            return render_template("organizer/event_form.html", event=event), 400
        event.title = request.form["title"].strip()
        event.description = request.form.get("description", "").strip()
        event.venue = request.form["venue"].strip()
        event.capacity = capacity_limit
        event.status = request.form.get("status", event.status)
        event.starts_at = starts
        event.ends_at = ends
        capacity_record = Capacity.query.filter_by(event_id=event.id).first()
        if capacity_record:
            capacity_record.capacity_limit = capacity_limit
        else:
            db.session.add(Capacity(event_id=event.id, capacity_limit=capacity_limit))
        db.session.add(AuditLog(actor_id=current_user.id, action="event_edit", entity_type="event", entity_id=event.id))
        db.session.commit()
        flash("Event updated.", "success")
        return redirect(url_for("organizer.event_detail", event_id=event.id))
    return render_template("organizer/event_form.html", event=event)


@organizer_bp.route("/events/<int:event_id>/sessions/create", methods=["POST"])
@login_required
@roles_required("organizer")
def session_create(event_id):
    event = Event.query.filter_by(id=event_id, organizer_id=current_user.id).first_or_404()
    try:
        starts = datetime.strptime(request.form["starts_at"], "%Y-%m-%dT%H:%M")
        ends = datetime.strptime(request.form["ends_at"], "%Y-%m-%dT%H:%M")
        capacity_limit = int(request.form["capacity"])
        if ends <= starts or capacity_limit < 1 or starts < event.starts_at or ends > event.ends_at:
            raise ValueError
        session = Session(event_id=event.id, name=request.form["name"].strip(),
                          starts_at=starts, ends_at=ends,
                          capacity=capacity_limit, status=request.form.get("status", "draft"))
        opens_text = request.form.get("checkin_opens_at", "").strip()
        closes_text = request.form.get("checkin_closes_at", "").strip()
        if opens_text:
            session.checkin_opens_at = datetime.strptime(opens_text, "%Y-%m-%dT%H:%M")
        if closes_text:
            session.checkin_closes_at = datetime.strptime(closes_text, "%Y-%m-%dT%H:%M")
        db.session.add(session)
        db.session.flush()
        db.session.add(Capacity(session_id=session.id, capacity_limit=capacity_limit))
        db.session.add(AuditLog(actor_id=current_user.id, action="session_create",
                                entity_type="session", entity_id=session.id))
        db.session.commit()
        flash("Session created.", "success")
    except (ValueError, KeyError):
        db.session.rollback()
        flash("Please provide valid session details.", "error")
    return redirect(url_for("organizer.event_detail", event_id=event.id))


@organizer_bp.route("/events/<int:event_id>/sessions/<int:session_id>/edit", methods=["GET", "POST"])
@login_required
@roles_required("organizer")
def session_edit(event_id, session_id):
    event = Event.query.filter_by(id=event_id, organizer_id=current_user.id).first_or_404()
    session = Session.query.filter_by(id=session_id, event_id=event.id).first_or_404()
    if request.method == "POST":
        try:
            name = request.form["name"].strip()
            starts = datetime.strptime(request.form["starts_at"], "%Y-%m-%dT%H:%M")
            ends = datetime.strptime(request.form["ends_at"], "%Y-%m-%dT%H:%M")
            capacity_limit = int(request.form["capacity"])
            status = request.form.get("status", session.status)
            if not name or ends <= starts or capacity_limit < 1:
                raise ValueError
            if starts < event.starts_at or ends > event.ends_at:
                raise ValueError
            accepted_count = CheckIn.query.filter_by(
                session_id=session.id, status="accepted"
            ).count()
            if accepted_count > capacity_limit:
                raise ValueError
            session.name = name
            session.starts_at = starts
            session.ends_at = ends
            session.capacity = capacity_limit
            session.status = status
            opens_text = request.form.get("checkin_opens_at", "").strip()
            closes_text = request.form.get("checkin_closes_at", "").strip()
            session.checkin_opens_at = datetime.strptime(opens_text, "%Y-%m-%dT%H:%M") if opens_text else None
            session.checkin_closes_at = datetime.strptime(closes_text, "%Y-%m-%dT%H:%M") if closes_text else None
            capacity_record = Capacity.query.filter_by(session_id=session.id).first()
            if capacity_record:
                capacity_record.capacity_limit = capacity_limit
            else:
                db.session.add(Capacity(session_id=session.id, capacity_limit=capacity_limit))
            db.session.add(AuditLog(actor_id=current_user.id, action="session_edit",
                                    entity_type="session", entity_id=session.id))
            db.session.commit()
            flash("Session updated.", "success")
            return redirect(url_for("organizer.event_detail", event_id=event.id))
        except (ValueError, KeyError):
            db.session.rollback()
            flash("Provide valid session details; capacity cannot be below attendance.", "error")
            return render_template("organizer/session_form.html", event=event, session=session), 400
    return render_template("organizer/session_form.html", event=event, session=session)


@organizer_bp.route("/participants")
@login_required
@roles_required("organizer")
def participants():
    search = request.args.get("q", "").strip()
    query = Participant.query.join(Participant.user)
    if search:
        query = query.filter(db.or_(Participant.user.has(db.User.name.ilike(f"%{search}%")),
                                    Participant.participant_code.ilike(f"%{search}%")))
    return render_template("organizer/participants.html", participants=query.limit(200).all())


@organizer_bp.route("/reports/attendance.csv")
@login_required
@roles_required("organizer")
def attendance_csv():
    events = Event.query.filter_by(organizer_id=current_user.id).all()
    event_ids = [event.id for event in events]
    sessions = Session.query.filter(Session.event_id.in_(event_ids)).all() if event_ids else []
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Participant", "Email", "Session", "Checked At", "Status"])
    for session in sessions:
        for checkin in session.checkins:
            writer.writerow([checkin.participant.user.name, checkin.participant.user.email,
                             session.name, checkin.checked_at.isoformat(), checkin.status])
    return Response(output.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment;filename=eventsync-attendance.csv"})


@organizer_bp.route("/audit")
@login_required
@roles_required("organizer")
def audit_history():
    action = request.args.get("action", "").strip()
    query = AuditLog.query
    if action:
        query = query.filter(AuditLog.action.ilike(f"%{action}%"))
    entries = query.order_by(AuditLog.created_at.desc()).limit(200).all()
    return render_template("organizer/audit.html", entries=entries, action=action)
