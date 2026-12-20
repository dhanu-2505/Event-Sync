from datetime import datetime, timedelta, timezone
from hashlib import sha256
from secrets import token_urlsafe
from flask import Blueprint, render_template, request, redirect, url_for, flash, abort, current_app
from flask_login import login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from app.extensions import db
from app.models import User, Participant, PasswordResetToken, AuditLog

auth_bp = Blueprint("auth", __name__)


@auth_bp.route("/login/participant", methods=["GET", "POST"])
def participant_login():
    return login_for_role("participant")


@auth_bp.route("/login/checker", methods=["GET", "POST"])
def checker_login():
    return login_for_role("checker")


@auth_bp.route("/login/organizer", methods=["GET", "POST"])
def organizer_login():
    return login_for_role("organizer")


def login_for_role(role):
    if current_user.is_authenticated:
        if current_user.role == role:
            return redirect_dashboard(current_user)
        flash("Your account does not have permission to access this portal.", "error")
        return render_template("auth/login.html", requested_role=role), 403
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        remember = request.form.get("remember") == "on"
        user = User.query.filter_by(email=email).first()
        if not user or not check_password_hash(user.password_hash, password):
            flash("Invalid email or password.", "error")
            return render_template("auth/login.html", requested_role=role), 401
        if not user.is_active:
            flash("This account is inactive.", "error")
            return render_template("auth/login.html", requested_role=role), 403
        if user.role != role:
            flash("Your account does not have permission to access this portal.", "error")
            return render_template("auth/login.html", requested_role=role), 403
        login_user(user, remember=remember)
        db.session.add(AuditLog(actor_id=user.id, action="login", entity_type="auth",
                                details={"role": role}))
        db.session.commit()
        return redirect_dashboard(user)
    return render_template("auth/login.html", requested_role=role)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect_dashboard(current_user)
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        requested_role = request.form.get("role", "").strip()
        remember = request.form.get("remember") == "on"
        user = User.query.filter_by(email=email).first()
        if not user or not check_password_hash(user.password_hash, password):
            flash("Invalid email or password.", "error")
            return render_template("auth/login.html"), 401
        if not user.is_active:
            flash("This account is inactive.", "error")
            return render_template("auth/login.html"), 403
        if requested_role in ("participant", "checker", "organizer") and user.role != requested_role:
            flash("Your account does not have permission to access this portal.", "error")
            return render_template("auth/login.html", requested_role=requested_role), 403
        login_user(user, remember=remember)
        db.session.add(AuditLog(actor_id=user.id, action="login", entity_type="auth"))
        db.session.commit()
        return redirect_dashboard(user)
    return render_template("auth/login.html", requested_role=request.args.get("role", "").strip())


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    return register_participant()


@auth_bp.route("/register/participant", methods=["GET", "POST"])
def participant_register():
    return register_participant()


def register_participant():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", password)
        if len(name) < 2 or "@" not in email or len(password) < 8 or password != confirm_password:
            flash("Enter a valid name, email, matching passwords, and a password of at least 8 characters.", "error")
            return render_template("auth/register.html", requested_role="participant"), 400
        if User.query.filter_by(email=email).first():
            flash("An account with this email already exists.", "error")
            return render_template("auth/register.html", requested_role="participant"), 409
        user = User(name=name, email=email, password_hash=generate_password_hash(password), role="participant")
        db.session.add(user)
        db.session.flush()
        db.session.add(Participant(user_id=user.id, participant_code="EVT-" + token_urlsafe(10).upper()))
        db.session.add(AuditLog(actor_id=user.id, action="register", entity_type="user", entity_id=user.id))
        db.session.commit()
        flash("Account created successfully. Please log in.", "success")
        return redirect(url_for("auth.participant_login"))
    return render_template("auth/register.html", requested_role="participant")


@auth_bp.route("/register/checker", methods=["GET", "POST"])
def checker_register():
    if not current_user.is_authenticated:
        abort(403)
    if current_user.role != "organizer":
        abort(403)
    return register_privileged("checker")


@auth_bp.route("/register/organizer", methods=["GET", "POST"])
def organizer_register():
    if not current_user.is_authenticated:
        setup_token = request.form.get("setup_token", "").strip() or request.headers.get("X-Setup-Token", "").strip()
        setup_token_config = current_app.config.get("ORGANIZER_SETUP_TOKEN", "")
        setup_enabled = bool(setup_token_config and setup_token == setup_token_config)
        if not setup_enabled:
            abort(403)
    elif current_user.role != "organizer":
        abort(403)
    return register_privileged("organizer")


def register_privileged(role):
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")
        if len(name) < 2 or "@" not in email or len(password) < 8 or password != confirm_password:
            flash("Enter a valid name, email, matching passwords, and a password of at least 8 characters.", "error")
            return render_template("auth/register.html", requested_role=role), 400
        if User.query.filter_by(email=email).first():
            flash("An account with this email already exists.", "error")
            return render_template("auth/register.html", requested_role=role), 409
        user = User(name=name, email=email, password_hash=generate_password_hash(password), role=role)
        db.session.add(user)
        db.session.flush()
        db.session.add(AuditLog(actor_id=current_user.id if current_user.is_authenticated else user.id,
                                action="privileged_register", entity_type="user",
                                entity_id=user.id, details={"role": role}))
        db.session.commit()
        flash(f"{role.capitalize()} account created successfully.", "success")
        return redirect(url_for(f"{role}.dashboard" if role != "participant" else "participant.dashboard"))
    return render_template("auth/register.html", requested_role=role)


@auth_bp.route("/logout")
@login_required
def logout():
    logout_user()
    flash("You have been logged out.", "success")
    return redirect(url_for("public.landing"))


@auth_bp.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        user = User.query.filter_by(email=email).first()
        if user:
            raw = token_urlsafe(32)
            token = PasswordResetToken(
                user_id=user.id,
                token_hash=sha256(raw.encode()).hexdigest(),
                expires_at=datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=1),
            )
            db.session.add(token)
            db.session.commit()
            flash("If the account exists, a reset workflow is ready. Development demo token: " + raw, "success")
        else:
            flash("If the account exists, reset instructions have been issued.", "success")
    return render_template("auth/forgot_password.html")


@auth_bp.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):
    token_hash = sha256(token.encode()).hexdigest()
    reset = PasswordResetToken.query.filter_by(token_hash=token_hash).first()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if not reset or reset.used_at or reset.expires_at < now:
        flash("This password reset link is invalid or expired.", "error")
        return render_template("auth/reset_password.html", invalid=True), 410
    if request.method == "POST":
        password = request.form.get("password", "")
        if len(password) < 8:
            flash("Password must contain at least 8 characters.", "error")
            return render_template("auth/reset_password.html"), 400
        reset.user.password_hash = generate_password_hash(password)
        reset.used_at = now
        db.session.add(AuditLog(actor_id=reset.user_id, action="password_reset", entity_type="user",
                                entity_id=reset.user_id))
        db.session.commit()
        flash("Password updated. Please sign in.", "success")
        return redirect(url_for("auth.login"))
    return render_template("auth/reset_password.html", invalid=False)


def redirect_dashboard(user):
    if user.role == "organizer":
        return redirect(url_for("organizer.dashboard"))
    if user.role == "checker":
        return redirect(url_for("checker.dashboard"))
    return redirect(url_for("participant.dashboard"))
