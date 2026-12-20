from flask import Blueprint, render_template, request, jsonify, make_response
from flask_login import login_required, current_user
from app.models import Session, CheckIn, Event
from app.services import roles_required
from app.services.checkin_service import verify_checkin

checker_bp = Blueprint("checker", __name__, url_prefix="/checker")


@checker_bp.route("/dashboard")
@login_required
@roles_required("checker")
def dashboard():
    sessions = Session.query.filter_by(status="open").order_by(Session.starts_at).all()
    events = Event.query.filter_by(status="published").order_by(Event.title).all()
    recent = CheckIn.query.filter_by(status="accepted").order_by(CheckIn.checked_at.desc()).limit(10).all()
    response = make_response(render_template("checker/dashboard.html", events=events, sessions=sessions, recent=recent))
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return response


@checker_bp.route("/api/checkin", methods=["POST"])
@login_required
@roles_required("checker")
def api_checkin():
    token = request.json.get("token", "") if request.is_json else request.form.get("token", "")
    idempotency_key = request.json.get("idempotency_key") if request.is_json else request.form.get("idempotency_key")
    try:
        session_id = int(request.json.get("session_id") if request.is_json else request.form.get("session_id"))
    except (TypeError, ValueError):
        return jsonify({"status": "INVALID", "message": "Invalid Session"}), 400
    result, status = verify_checkin(token, session_id, current_user.id, idempotency_key)
    return jsonify(result), status
