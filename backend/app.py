import os
import sqlite3
import uuid
import json
import secrets
from datetime import datetime, timedelta, timezone
from flask import Flask, flash, redirect, render_template, request, session, url_for, g, current_app, abort
from werkzeug.utils import secure_filename

from .config import Config
from .database import init_db, get_db
from .auth import (
    normalize_email,
    validate_email_rfc,
    check_domain_typos,
    validate_password_strength,
    hash_password,
    verify_password,
    generate_otp,
    send_otp_email
)
from .ml_engine import load_or_train_model, predict_readiness as ml_predict_readiness
from .recommend import get_career_recommendations

try:
    from PyPDF2 import PdfReader
except ImportError:  # pragma: no cover
    PdfReader = None

ALLOWED_EXTENSIONS = {"pdf"}

import csv

def log_registration_to_csv(db_instance_path, name, email, target_role):
    csv_path = os.path.join(db_instance_path, "registrations.csv")
    file_exists = os.path.isfile(csv_path)
    try:
        with open(csv_path, mode="a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            if not file_exists:
                writer.writerow(["Timestamp", "Name", "Email", "Target Role"])
            writer.writerow([datetime.now(timezone.utc).isoformat(), name, email, target_role])
    except Exception as e:
        print(f"Failed to log registration to CSV: {e}")

def log_login_to_csv(db_instance_path, email, ip_address, status):
    csv_path = os.path.join(db_instance_path, "logins.csv")
    file_exists = os.path.isfile(csv_path)
    try:
        with open(csv_path, mode="a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            if not file_exists:
                writer.writerow(["Timestamp", "Email", "IP Address", "Status"])
            writer.writerow([datetime.now(timezone.utc).isoformat(), email, ip_address, status])
    except Exception as e:
        print(f"Failed to log login to CSV: {e}")

def create_app(test_config=None):
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    app = Flask(
        __name__,
        template_folder=os.path.join(project_root, "frontend", "templates"),
        static_folder=os.path.join(project_root, "frontend", "static"),
        instance_path=os.path.join(project_root, "instance"),
    )
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)

    # Initialize directories
    os.makedirs(os.path.dirname(app.config["DATABASE"]), exist_ok=True)
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

    # Context DB helper
    def get_app_db():
        conn = get_db(app.config["DATABASE"])
        return conn

    # Initial database structures
    with app.app_context():
        init_db(app.config["DATABASE"])
        model_path = os.path.join(app.instance_path, "random_forest_model.pkl")
        app.config["ML_MODEL"] = load_or_train_model(model_path)

    # ------------------ Security Filters ------------------
    @app.before_request
    def load_logged_in_user():
        student_id = session.get("student_id")
        if student_id is None:
            g.user = None
        else:
            conn = get_app_db()
            g.user = conn.execute("SELECT * FROM users WHERE id = ?", (student_id,)).fetchone()
            conn.close()

    @app.before_request
    def enforce_csrf_and_security():
        # Ensure session has CSRF token
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_hex(32)
        
        # Enforce secure cookies headers
        # Note: session is automatically protected, but we can set headers
        
        if request.method == "POST":
            # Allow tests to bypass CSRF validation
            if app.config.get("TESTING"):
                return
                
            token = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token")
            if not token or token != session.get("csrf_token"):
                # Log CSRF failure
                ip = request.remote_addr or "127.0.0.1"
                conn = get_app_db()
                conn.execute(
                    "INSERT INTO audit_logs (user_id, action, details, ip_address, timestamp) VALUES (?, ?, ?, ?, ?)",
                    (None, "CSRF_FAILURE", f"Failed CSRF token check on endpoint: {request.path}", ip, datetime.now(timezone.utc).isoformat())
                )
                conn.commit()
                conn.close()
                abort(400, "Security Warning: CSRF token missing or mismatch.")

    @app.after_request
    def set_secure_headers(response):
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        response.headers["Content-Security-Policy"] = "default-src 'self' https://cdn.jsdelivr.net; img-src 'self' data:; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com;"
        return response

    # ------------------ Custom Rate Limiting ------------------
    def is_rate_limited(ip_address, action, limit=10, window_minutes=1):
        """Simple rate limiter checking logs table."""
        conn = get_app_db()
        cutoff = (datetime.now(timezone.utc) - timedelta(minutes=window_minutes)).isoformat()
        count = conn.execute(
            "SELECT COUNT(*) FROM audit_logs WHERE ip_address = ? AND action = ? AND timestamp > ?",
            (ip_address, action, cutoff)
        ).fetchone()[0]
        conn.close()
        return count >= limit

    # ------------------ Routes ------------------
    @app.route("/")
    def home():
        return render_template("index.html")

    @app.route("/register", methods=["GET", "POST"])
    def register():
        if request.method == "POST":
            name = request.form.get("name", "").strip()
            email = normalize_email(request.form.get("email"))
            password = request.form.get("password")
            target_role = request.form.get("target_role", "").strip()
            ip = request.remote_addr or "127.0.0.1"

            if is_rate_limited(ip, "ACCOUNT_REGISTRATION", limit=3, window_minutes=2):
                flash("Too many registration attempts. Please wait 2 minutes.")
                return render_template("register.html")

            # 1. Validation Checks
            if not all([name, email, password, target_role]):
                flash("Please complete all registration fields.")
                return render_template("register.html")

            if not validate_email_rfc(email):
                flash("Invalid email address syntax.")
                return render_template("register.html")

            if check_domain_typos(email):
                flash("It looks like you made a typo in your email domain (e.g. gamil.com). Please check and re-enter.")
                return render_template("register.html")

            pw_ok, pw_err = validate_password_strength(password)
            if not pw_ok:
                flash(pw_err)
                return render_template("register.html")

            # 2. Check duplicates
            conn = get_app_db()
            existing = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
            if existing:
                conn.close()
                flash("An account is already registered with this email.")
                return render_template("register.html")

            # 3. Create User
            hashed = hash_password(password)
            conn.execute(
                """
                INSERT INTO users (name, email, password, target_role, is_verified, failed_login_attempts, created_at)
                VALUES (?, ?, ?, ?, 0, 0, ?)
                """,
                (name, email, hashed, target_role, datetime.now(timezone.utc).isoformat())
            )
            
            # Save to CSV
            log_registration_to_csv(app.instance_path, name, email, target_role)
            
            # 4. Generate OTP Code for Verification
            otp = generate_otp()
            expiry = (datetime.now(timezone.utc) + timedelta(minutes=app.config["OTP_EXPIRY_MINUTES"])).isoformat()
            
            conn.execute(
                "INSERT INTO otp_codes (email, code, otp_type, expires_at, attempts, created_at) VALUES (?, ?, ?, ?, 0, ?)",
                (email, otp, "verification", expiry, datetime.now(timezone.utc).isoformat())
            )
            
            # Log audit
            conn.execute(
                "INSERT INTO audit_logs (user_id, action, details, ip_address, timestamp) VALUES (?, ?, ?, ?, ?)",
                (None, "ACCOUNT_REGISTRATION", f"Registered account (pending verification): {email}", ip, datetime.now(timezone.utc).isoformat())
            )
            
            conn.commit()
            conn.close()

            # 5. Send OTP
            send_otp_email(app.config, email, otp, "verification")
            
            flash("Registration successful. A 6-digit verification code has been sent to your email.")
            return redirect(url_for("verify_otp", email=email, type="verification"))

        return render_template("register.html")

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            email = normalize_email(request.form.get("email"))
            password = request.form.get("password")
            ip = request.remote_addr or "127.0.0.1"

            if is_rate_limited(ip, "LOGIN_ATTEMPT", limit=10, window_minutes=1):
                flash("Too many attempts. Please try again in a minute.")
                return render_template("login.html")

            conn = get_app_db()
            user = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
            
            # Check Lockout Status
            if user and user["locked_until"]:
                locked_time = datetime.fromisoformat(user["locked_until"])
                if datetime.now(timezone.utc) < locked_time:
                    # Log Audit Lockout
                    conn.execute(
                        "INSERT INTO login_logs (ip_address, email, status, timestamp) VALUES (?, ?, ?, ?)",
                        (ip, email, "locked_out", datetime.now(timezone.utc).isoformat())
                    )
                    conn.commit()
                    conn.close()
                    flash(f"Account locked temporarily due to too many failed attempts. Try again after {locked_time.strftime('%Y-%m-%d %H:%M:%S')} UTC.")
                    return render_template("login.html")

            # Check Authentication
            if user and verify_password(password, user["password"]):
                # Check Email Verification Status
                if not user["is_verified"]:
                    # Resend code if missing
                    conn.execute("DELETE FROM otp_codes WHERE email = ? AND otp_type = ?", (email, "verification"))
                    otp = generate_otp()
                    expiry = (datetime.now(timezone.utc) + timedelta(minutes=app.config["OTP_EXPIRY_MINUTES"])).isoformat()
                    conn.execute(
                        "INSERT INTO otp_codes (email, code, otp_type, expires_at, attempts, created_at) VALUES (?, ?, ?, ?, 0, ?)",
                        (email, otp, "verification", expiry, datetime.now(timezone.utc).isoformat())
                    )
                    conn.commit()
                    conn.close()
                    send_otp_email(app.config, email, otp, "verification")
                    flash("Please verify your email address to log in. A new passcode has been sent.")
                    return redirect(url_for("verify_otp", email=email, type="verification"))

                # Reset lockout attempts
                conn.execute(
                    "UPDATE users SET failed_login_attempts = 0, locked_until = NULL WHERE id = ?",
                    (user["id"],)
                )
                
                # Check for active 2FA OTP created in the last 60 seconds to prevent duplicates
                existing_otp = conn.execute(
                    "SELECT created_at FROM otp_codes WHERE email = ? AND otp_type = '2fa' ORDER BY id DESC LIMIT 1",
                    (email,)
                ).fetchone()
                
                if existing_otp:
                    created_time = datetime.fromisoformat(existing_otp["created_at"])
                    if datetime.now(timezone.utc) - created_time < timedelta(seconds=60):
                        session["pending_2fa_user_id"] = user["id"]
                        conn.close()
                        flash("A login passcode has already been sent to your email. Please enter it below.")
                        return redirect(url_for("verify_otp", email=email, type="2fa"))
                
                # Generate 2FA Passcode (Mandatory) - Invalidate previous
                conn.execute("DELETE FROM otp_codes WHERE email = ? AND otp_type = ?", (email, "2fa"))
                otp = generate_otp()
                expiry = (datetime.now(timezone.utc) + timedelta(minutes=app.config["OTP_EXPIRY_MINUTES"])).isoformat()
                
                conn.execute(
                    "INSERT INTO otp_codes (email, code, otp_type, expires_at, attempts, created_at) VALUES (?, ?, ?, ?, 0, ?)",
                    (email, otp, "2fa", expiry, datetime.now(timezone.utc).isoformat())
                )
                
                conn.commit()
                conn.close()

                # Send 2FA OTP
                send_otp_email(app.config, email, otp, "2fa")
                
                # Store user ID as pending 2FA authentication state
                session["pending_2fa_user_id"] = user["id"]
                flash("Verification required. Enter the 6-digit login passcode sent to your email.")
                return redirect(url_for("verify_otp", email=email, type="2fa"))

            else:
                # Failed Credentials
                if user:
                    attempts = user["failed_login_attempts"] + 1
                    locked_until = None
                    if attempts >= app.config["MAX_LOGIN_ATTEMPTS"]:
                        locked_until = (datetime.now(timezone.utc) + timedelta(minutes=app.config["LOCKOUT_DURATION_MINUTES"])).isoformat()
                        flash("Too many failed credentials. Your account is locked for 10 minutes.")
                    else:
                        flash(f"Invalid credentials. Attempt {attempts} of {app.config['MAX_LOGIN_ATTEMPTS']}.")
                    
                    conn.execute(
                        "UPDATE users SET failed_login_attempts = ?, locked_until = ? WHERE id = ?",
                        (attempts, locked_until, user["id"])
                    )
                else:
                    flash("Invalid credentials.")
                
                conn.execute(
                    "INSERT INTO login_logs (ip_address, email, status, timestamp) VALUES (?, ?, ?, ?)",
                    (ip, email, "failed_credentials", datetime.now(timezone.utc).isoformat())
                )
                conn.commit()
                conn.close()
                # Save to CSV
                log_login_to_csv(app.instance_path, email, ip, "failed_credentials")

        return render_template("login.html")

    @app.route("/forgot-password", methods=["GET", "POST"])
    def forgot_password():
        if request.method == "POST":
            email = normalize_email(request.form.get("email"))
            ip = request.remote_addr or "127.0.0.1"
            if not validate_email_rfc(email):
                flash("Please enter a valid email address.")
                return render_template("forgot_password.html")
            if is_rate_limited(ip, "PASSWORD_RESET_REQUEST", limit=3, window_minutes=15):
                flash("Too many reset requests. Please wait 15 minutes.")
                return render_template("forgot_password.html")
            conn = get_app_db()
            user = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
            if user:
                conn.execute("DELETE FROM otp_codes WHERE email = ? AND otp_type = ?", (email, "password_reset"))
                otp = generate_otp()
                expiry = (datetime.now(timezone.utc) + timedelta(minutes=app.config["OTP_EXPIRY_MINUTES"])).isoformat()
                conn.execute("INSERT INTO otp_codes (email, code, otp_type, expires_at, attempts, created_at) VALUES (?, ?, ?, ?, 0, ?)", (email, otp, "password_reset", expiry, datetime.now(timezone.utc).isoformat()))
                conn.execute("INSERT INTO audit_logs (user_id, action, details, ip_address, timestamp) VALUES (?, ?, ?, ?, ?)", (user["id"], "PASSWORD_RESET_REQUEST", "Password reset OTP requested", ip, datetime.now(timezone.utc).isoformat()))
                conn.commit()
                conn.close()
                send_otp_email(app.config, email, otp, "password reset")
                flash("If an account exists for that email, a reset passcode has been sent.")
                return redirect(url_for("verify_otp", email=email, type="password_reset"))
            conn.close()
            flash("If an account exists for that email, a reset passcode has been sent.")
            return redirect(url_for("login"))
        return render_template("forgot_password.html")

    @app.route("/reset-password", methods=["GET", "POST"])
    def reset_password():
        email = session.get("password_reset_email")
        if not email:
            flash("Please verify a password-reset passcode first.")
            return redirect(url_for("forgot_password"))
        if request.method == "POST":
            password = request.form.get("password", "")
            confirm_password = request.form.get("confirm_password", "")
            if password != confirm_password:
                flash("Passwords do not match.")
                return render_template("reset_password.html")
            pw_ok, pw_err = validate_password_strength(password)
            if not pw_ok:
                flash(pw_err)
                return render_template("reset_password.html")
            conn = get_app_db()
            user = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
            if not user:
                conn.close()
                session.pop("password_reset_email", None)
                flash("Account not found. Please request a new reset link.")
                return redirect(url_for("forgot_password"))
            conn.execute("UPDATE users SET password = ?, failed_login_attempts = 0, locked_until = NULL WHERE id = ?", (hash_password(password), user["id"]))
            conn.execute("INSERT INTO audit_logs (user_id, action, details, ip_address, timestamp) VALUES (?, ?, ?, ?, ?)", (user["id"], "PASSWORD_RESET_SUCCESS", "Password reset completed", request.remote_addr or "127.0.0.1", datetime.now(timezone.utc).isoformat()))
            conn.commit()
            conn.close()
            session.pop("password_reset_email", None)
            flash("Your password has been reset. Please sign in with your new password.")
            return redirect(url_for("login"))
        return render_template("reset_password.html")

    @app.route("/verify-otp", methods=["GET", "POST"])
    def verify_otp():
        email = normalize_email(request.args.get("email"))
        otp_type = request.args.get("type", "verification")
        ip = request.remote_addr or "127.0.0.1"

        if not email or otp_type not in {"verification", "2fa", "password_reset"}:
            flash("Bad Request: Email parameter is missing.")
            return redirect(url_for("login"))

        if request.method == "POST":
            code_input = request.form.get("otp_code", "").strip()
            
            conn = get_app_db()
            otp_row = conn.execute(
                "SELECT * FROM otp_codes WHERE email = ? AND otp_type = ? ORDER BY id DESC LIMIT 1",
                (email, otp_type)
            ).fetchone()

            if not otp_row:
                conn.close()
                flash("No active passcode found. Please request a new one.")
                return render_template("verify_otp.html", email=email, type=otp_type)

            # Retrieve user context for both success and error logging paths
            user = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()

            # Check Attempts limit
            if otp_row["attempts"] >= app.config["MAX_OTP_ATTEMPTS"]:
                conn.execute("DELETE FROM otp_codes WHERE email = ? AND otp_type = ?", (email, otp_type))
                conn.commit()
                conn.close()
                flash("Maximum validation attempts exceeded. Please request a new passcode.")
                return render_template("verify_otp.html", email=email, type=otp_type)

            # Check Expiration
            expiry = datetime.fromisoformat(otp_row["expires_at"])
            if datetime.now(timezone.utc) > expiry:
                conn.close()
                flash("Passcode expired. Please click Resend to get a new code.")
                return render_template("verify_otp.html", email=email, type=otp_type)

            # Validate OTP Code
            if code_input == otp_row["code"]:
                # Success! Delete OTP
                conn.execute("DELETE FROM otp_codes WHERE email = ? AND otp_type = ?", (email, otp_type))
                
                if otp_type == "verification":
                    conn.execute("UPDATE users SET is_verified = 1 WHERE email = ?", (email,))
                    conn.execute(
                        "INSERT INTO audit_logs (user_id, action, details, ip_address, timestamp) VALUES (?, ?, ?, ?, ?)",
                        (user["id"] if user else None, "EMAIL_VERIFICATION_SUCCESS", f"Email verified: {email}", ip, datetime.now(timezone.utc).isoformat())
                    )
                    conn.commit()
                    conn.close()
                    
                    # Direct Login (No double verification right after registration!)
                    session["student_id"] = user["id"]
                    log_login_to_csv(app.instance_path, email, ip, "success")
                    flash("Email verified and logged in successfully!")
                    return redirect(url_for("dashboard"))
                    
                elif otp_type == "2fa":
                    # Confirm login
                    pending_uid = session.get("pending_2fa_user_id")
                    if not pending_uid or (user and user["id"] != pending_uid):
                        conn.close()
                        flash("Verification context mismatch. Please try logging in again.")
                        return redirect(url_for("login"))
                        
                    session["student_id"] = user["id"]
                    session.pop("pending_2fa_user_id", None)
                    
                    # Log login
                    conn.execute(
                        "INSERT INTO login_logs (ip_address, email, status, timestamp) VALUES (?, ?, ?, ?)",
                        (ip, email, "success", datetime.now(timezone.utc).isoformat())
                    )
                    conn.execute(
                        "INSERT INTO audit_logs (user_id, action, details, ip_address, timestamp) VALUES (?, ?, ?, ?, ?)",
                        (user["id"], "LOGIN_SUCCESS_2FA", f"Logged in with 2FA: {email}", ip, datetime.now(timezone.utc).isoformat())
                    )
                    conn.commit()
                    conn.close()
                    # Save to CSV
                    log_login_to_csv(app.instance_path, email, ip, "success")
                    flash("Login successful!")
                    return redirect(url_for("dashboard"))

                elif otp_type == "password_reset":
                    if not user:
                        conn.close()
                        flash("Account not found. Please request a new reset code.")
                        return redirect(url_for("forgot_password"))
                    conn.execute("INSERT INTO audit_logs (user_id, action, details, ip_address, timestamp) VALUES (?, ?, ?, ?, ?)", (user["id"], "PASSWORD_RESET_OTP_VERIFIED", "Password reset OTP verified", ip, datetime.now(timezone.utc).isoformat()))
                    conn.commit()
                    conn.close()
                    session["password_reset_email"] = email
                    return redirect(url_for("reset_password"))
            else:
                # Failed OTP attempt
                new_attempts = otp_row["attempts"] + 1
                conn.execute(
                    "UPDATE otp_codes SET attempts = ? WHERE id = ?",
                    (new_attempts, otp_row["id"])
                )
                conn.execute(
                    "INSERT INTO audit_logs (user_id, action, details, ip_address, timestamp) VALUES (?, ?, ?, ?, ?)",
                    (user["id"] if user else None, "OTP_FAILED_ATTEMPT", f"Type: {otp_type}, Attempt {new_attempts} of {app.config['MAX_OTP_ATTEMPTS']}", ip, datetime.now(timezone.utc).isoformat())
                )
                conn.commit()
                conn.close()
                
                if new_attempts >= app.config["MAX_OTP_ATTEMPTS"]:
                    flash("Maximum validation attempts exceeded. Please request a new passcode.")
                else:
                    flash(f"Invalid passcode. Attempt {new_attempts} of {app.config['MAX_OTP_ATTEMPTS']}.")

        return render_template("verify_otp.html", email=email, type=otp_type)

    @app.route("/resend-otp")
    def resend_otp():
        email = normalize_email(request.args.get("email"))
        otp_type = request.args.get("type", "verification")
        ip = request.remote_addr or "127.0.0.1"

        if not email:
            flash("Email parameter is missing.")
            return redirect(url_for("login"))

        if is_rate_limited(ip, "RESEND_OTP", limit=5, window_minutes=2):
            flash("Too many resend requests. Please wait 2 minutes.")
            return redirect(url_for("verify_otp", email=email, type=otp_type))

        conn = get_app_db()
        user = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        
        if otp_type == "verification" and user and user["is_verified"]:
            conn.close()
            flash("Account is already verified. Please sign in.")
            return redirect(url_for("login"))

        if otp_type == "password_reset" and not user:
            conn.close()
            flash("Please request a reset code using a registered email address.")
            return redirect(url_for("forgot_password"))

        # Generate new OTP
        conn.execute("DELETE FROM otp_codes WHERE email = ? AND otp_type = ?", (email, otp_type))
        otp = generate_otp()
        expiry = (datetime.now(timezone.utc) + timedelta(minutes=app.config["OTP_EXPIRY_MINUTES"])).isoformat()
        
        conn.execute(
            "INSERT INTO otp_codes (email, code, otp_type, expires_at, attempts, created_at) VALUES (?, ?, ?, ?, 0, ?)",
            (email, otp, otp_type, expiry, datetime.now(timezone.utc).isoformat())
        )
        conn.execute(
            "INSERT INTO audit_logs (user_id, action, details, ip_address, timestamp) VALUES (?, ?, ?, ?, ?)",
            (user["id"] if user else None, "RESEND_OTP", f"Resent OTP type: {otp_type} for email: {email}", ip, datetime.now(timezone.utc).isoformat())
        )
        conn.commit()
        conn.close()

        # Send
        send_otp_email(app.config, email, otp, otp_type)
        flash("A new 6-digit passcode has been sent to your email.")
        return redirect(url_for("verify_otp", email=email, type=otp_type))

    @app.route("/logout")
    def logout():
        session.pop("student_id", None)
        session.pop("pending_2fa_user_id", None)
        return redirect(url_for("home"))

    @app.route("/dashboard")
    def dashboard():
        if not g.user:
            return redirect(url_for("login"))
            
        # Get query parameters for Roles Catalog Search and Pagination
        search_query = request.args.get("search", "").strip()
        category_filter = request.args.get("category", "").strip()
        try:
            page = int(request.args.get("page", 1))
        except ValueError:
            page = 1
        limit = 6
        offset = (page - 1) * limit

        conn = get_app_db()
        
        # Load categories
        cats_rows = conn.execute("SELECT DISTINCT category FROM roles ORDER BY category").fetchall()
        categories = [c["category"] for c in cats_rows]

        # Construct roles catalog query
        query = "SELECT * FROM roles WHERE 1=1"
        params = []
        
        if search_query:
            query += " AND (title LIKE ? OR description LIKE ?)"
            params.extend([f"%{search_query}%", f"%{search_query}%"])
            
        if category_filter:
            query += " AND category = ?"
            params.append(category_filter)

        # Get total roles count for pagination math
        total_count = conn.execute(f"SELECT COUNT(*) FROM ({query})", params).fetchone()[0]
        total_pages = max(1, (total_count + limit - 1) // limit)

        # Retrieve roles page
        query += " ORDER BY title LIMIT ? OFFSET ?"
        params.extend([limit, offset])
        roles = conn.execute(query, params).fetchall()

        # Retrieve student assessment results and historical details
        result = conn.execute("SELECT * FROM analysis_results WHERE user_id = ? ORDER BY id DESC LIMIT 1", (g.user["id"],)).fetchone()
        
        history_rows = conn.execute(
            "SELECT readiness_score, created_at FROM analysis_results WHERE user_id = ? ORDER BY id ASC", 
            (g.user["id"],)
        ).fetchall()
        history = [{"score": r["readiness_score"], "date": r["created_at"][:10]} for r in history_rows]

        resume = conn.execute("SELECT extracted_skills FROM resumes WHERE user_id = ? ORDER BY id DESC LIMIT 1", (g.user["id"],)).fetchone()
        extracted_skills = []
        if resume and resume["extracted_skills"]:
            extracted_skills = [s.strip() for s in resume["extracted_skills"].split(",")]
            
        # Target role baseline requirements
        target_role = g.user["target_role"]
        role_row = conn.execute("SELECT id FROM roles WHERE title = ? COLLATE NOCASE", (target_role,)).fetchone()
        role_reqs = []
        if role_row:
            skills_rows = conn.execute(
                "SELECT s.name FROM skills s JOIN role_skills rs ON rs.skill_id = s.id WHERE rs.role_id = ?",
                (role_row["id"],)
            ).fetchall()
            role_reqs = [s["name"] for s in skills_rows]
        
        # Load previous AI recommendations
        rec_row = conn.execute("SELECT recommended_roles FROM recommendations WHERE user_id = ? ORDER BY id DESC LIMIT 1", (g.user["id"],)).fetchone()
        recs = []
        if rec_row:
            try:
                recs = json.loads(rec_row["recommended_roles"])
            except Exception:
                pass

        conn.close()

        return render_template(
            "dashboard.html",
            student=g.user,
            result=result,
            history=history,
            extracted_skills=extracted_skills,
            role_reqs=role_reqs,
            roles=roles,
            categories=categories,
            search=search_query,
            category_filter=category_filter,
            page=page,
            total_pages=total_pages,
            recs=recs
        )

    @app.route("/roles/<int:role_id>")
    def role_detail(role_id):
        if not g.user:
            return redirect(url_for("login"))
            
        conn = get_app_db()
        role = conn.execute("SELECT * FROM roles WHERE id = ?", (role_id,)).fetchone()
        if not role:
            conn.close()
            abort(404, "Career path not found.")
            
        # Get required skills
        skills_rows = conn.execute(
            """
            SELECT s.name FROM skills s
            JOIN role_skills rs ON rs.skill_id = s.id
            WHERE rs.role_id = ?
            """,
            (role_id,)
        ).fetchall()
        skills = [s["name"] for s in skills_rows]
        conn.close()
        
        return render_template("role_detail.html", role=role, skills=skills)

    @app.route("/recommend", methods=["GET", "POST"])
    def recommend():
        if not g.user:
            return redirect(url_for("login"))

        conn = get_app_db()
        profile = conn.execute("SELECT * FROM user_profiles WHERE user_id = ?", (g.user["id"],)).fetchone()
        conn.close()

        if request.method == "POST":
            skills = request.form.get("skills", "").strip()
            interests = request.form.get("interests", "").strip()
            education = request.form.get("education", "").strip()
            personality = request.form.get("personality", "").strip()
            aptitude = request.form.get("aptitude", "").strip()
            preferred_industry = request.form.get("preferred_industry", "").strip()

            if not all([skills, interests, education, personality, aptitude, preferred_industry]):
                flash("Please complete all questions in the career questionnaire.")
                return render_template("recommend.html", profile=profile)

            # Update Profile
            conn = get_app_db()
            conn.execute(
                """
                INSERT INTO user_profiles (user_id, interests, education, personality, aptitude, preferred_industry, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                interests=excluded.interests,
                education=excluded.education,
                personality=excluded.personality,
                aptitude=excluded.aptitude,
                preferred_industry=excluded.preferred_industry,
                updated_at=excluded.updated_at
                """,
                (g.user["id"], interests, education, personality, aptitude, preferred_industry, datetime.now(timezone.utc).isoformat())
            )
            
            # Generate recommendations
            profile_dict = {
                "skills": skills,
                "interests": interests,
                "education": education,
                "personality": personality,
                "aptitude": aptitude,
                "preferred_industry": preferred_industry
            }
            
            recs = get_career_recommendations(app.config["DATABASE"], profile_dict, use_openrouter=True)
            
            # Save recommendations
            conn.execute("DELETE FROM recommendations WHERE user_id = ?", (g.user["id"],))
            conn.execute(
                "INSERT INTO recommendations (user_id, recommended_roles, created_at) VALUES (?, ?, ?)",
                (g.user["id"], json.dumps(recs), datetime.now(timezone.utc).isoformat())
            )
            conn.commit()
            conn.close()

            flash("AI Career recommendations compiled successfully!")
            return redirect(url_for("recommend_results"))

        return render_template("recommend.html", profile=profile)

    @app.route("/recommend/results")
    def recommend_results():
        if not g.user:
            return redirect(url_for("login"))

        conn = get_app_db()
        rec_row = conn.execute("SELECT recommended_roles FROM recommendations WHERE user_id = ? ORDER BY id DESC LIMIT 1", (g.user["id"],)).fetchone()
        conn.close()

        if not rec_row:
            flash("Please complete the career questionnaire first.")
            return redirect(url_for("recommend"))

        recs = json.loads(rec_row["recommended_roles"])
        return render_template("recommend_results.html", recs=recs)

    @app.route("/analyze", methods=["GET", "POST"])
    def analyze():
        if not g.user:
            return redirect(url_for("login"))
            
        if request.method == "POST":
            resume_file = request.files.get("resume")
            if not resume_file or not allowed_file(resume_file.filename):
                flash("Please upload a PDF resume.")
                return render_template("analyze.html")

            try:
                coding_score = float(request.form.get("coding_score", 0))
                aptitude_score = float(request.form.get("aptitude_score", 0))
                communication_score = float(request.form.get("communication_score", 0))
                project_count = int(request.form.get("project_count", 0))
            except ValueError:
                flash("Invalid scores submitted.")
                return render_template("analyze.html")

            target_role = request.form.get("target_role", "software_engineer").strip()

            filename = secure_filename(resume_file.filename)
            unique_name = f"{uuid.uuid4().hex}_{filename}"
            save_path = os.path.join(app.config["UPLOAD_FOLDER"], unique_name)
            resume_file.save(save_path)

            resume_text = read_resume_text(save_path)
            
            # Analyze using OpenRouter, fallback to local parsing on error
            assessment = call_openrouter_assessment(resume_text, target_role)
            if not assessment:
                print("OpenRouter call failed. Falling back to local assessment...")
                assessment = local_fallback_assessment(resume_text, target_role)

            extracted_skills = assessment.get("skills", ["general software development"])
            missing_skills = assessment.get("missing_skills", [])
            recommendations = assessment.get("recommendations", [])

            # Compute skill match percentage relative to DB role skills if available
            conn = get_app_db()
            role_row = conn.execute("SELECT id FROM roles WHERE title = ? COLLATE NOCASE", (target_role,)).fetchone()
            role_reqs = []
            if role_row:
                skills_rows = conn.execute(
                    "SELECT s.name FROM skills s JOIN role_skills rs ON rs.skill_id = s.id WHERE rs.role_id = ?",
                    (role_row["id"],)
                ).fetchall()
                role_reqs = [s["name"] for s in skills_rows]
            conn.close()

            if not role_reqs:
                # Local fallbacks for common roles
                role_reqs = ["python", "sql", "communication"]

            matched_skills = set(s.lower() for s in extracted_skills) & set(s.lower() for s in role_reqs)
            skill_match_percentage = round((len(matched_skills) / len(role_reqs)) * 100, 2) if role_reqs else 100.0

            # Run Random Forest classifier prediction
            model = app.config["ML_MODEL"]
            readiness_score, readiness_label = ml_predict_readiness(
                model,
                coding_score=coding_score,
                aptitude_score=aptitude_score,
                communication_score=communication_score,
                project_count=project_count,
                skill_match_percentage=skill_match_percentage
            )

            conn = get_app_db()
            conn.execute(
                "INSERT INTO resumes (user_id, file_name, extracted_skills, uploaded_at) VALUES (?, ?, ?, ?)",
                (
                    g.user["id"], 
                    unique_name, 
                    ", ".join(extracted_skills), 
                    datetime.now(timezone.utc).isoformat()
                ),
            )
            conn.execute(
                """
                INSERT INTO analysis_results (
                    user_id, readiness_score, readiness_label, 
                    coding_score, aptitude_score, communication_score, project_count, target_role,
                    missing_skills, recommendations, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    g.user["id"],
                    readiness_score,
                    readiness_label,
                    coding_score,
                    aptitude_score,
                    communication_score,
                    project_count,
                    target_role,
                    "; ".join(missing_skills),
                    "; ".join(recommendations),
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
            conn.commit()
            conn.close()

            # Format fields for results display
            return render_template(
                "results.html",
                readiness_score=readiness_score,
                readiness_label=readiness_label,
                coding_score=coding_score,
                aptitude_score=aptitude_score,
                communication_score=communication_score,
                project_count=project_count,
                target_role=target_role,
                extracted_skills=extracted_skills,
                missing_skills=missing_skills,
                recommendations=recommendations,
                skill_match_percentage=skill_match_percentage,
                datetime=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
            )
        conn = get_app_db()
        roles_rows = conn.execute("SELECT title FROM roles ORDER BY title").fetchall()
        conn.close()
        return render_template("analyze.html", roles=[r["title"] for r in roles_rows])

    return app


def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def read_resume_text(path):
    if PdfReader is not None:
        try:
            reader = PdfReader(path)
            pages = [page.extract_text() or "" for page in reader.pages]
            if pages:
                return "\n".join(pages)
        except Exception as e:
            print(f"PyPDF2 error: {e}")
            pass

    try:
        with open(path, "r", encoding="utf-8") as handle:
            return handle.read()
    except UnicodeDecodeError:
        with open(path, "rb") as handle:
            return handle.read().decode("utf-8", errors="ignore")


def call_openrouter_assessment(resume_text, target_role):
    """
    Evaluates resume text and target role using OpenRouter LLM APIs.
    """
    api_key = os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        print("API Key not found in environment variables.")
        return None
        
    url = "https://openrouter.ai/api/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "HTTP-Referer": "http://localhost:5000",
        "X-Title": "AI Career Intelligence Platform"
    }
    
    prompt = f"""
You are an expert AI Career Coach. Analyze the following candidate resume text and target job role.
Target Role: {target_role}
Candidate Resume Text:
---
{resume_text}
---

Your task is to:
1. Extract the technical and soft skills present in the resume.
2. Identify missing skills (gaps) that are crucial for the "{target_role}" role.
3. Recommend specific, personalized, actionable learning resources and paths (including website URLs like Coursera, Udemy, edX, Khan Academy, or free tutorials) for EACH missing skill to bridge the gap.

You must respond ONLY with a valid JSON object. Do not include markdown code blocks or any conversational text. The JSON object must match this schema:
{{
    "skills": ["skill1", "skill2", ...],
    "missing_skills": ["missing_skill1", "missing_skill2", ...],
    "recommendations": [
        "Learn [Skill] on [Platform]: [URL]",
        ...
    ]
}}
"""
    payload = {
        "model": "google/gemini-2.5-flash",
        "messages": [
            {"role": "user", "content": prompt}
        ],
        "response_format": {"type": "json_object"},
        "max_tokens": 1000
    }
    
    try:
        response = requests.post(url, headers=headers, json=payload, timeout=15)
        if response.status_code == 200:
            result = response.json()
            content = result["choices"][0]["message"]["content"].strip()
            # Remove any raw markdown backticks if returned
            if content.startswith("```json"):
                content = content[7:]
            if content.endswith("```"):
                content = content[:-3]
            content = content.strip()
            return json.loads(content)
        else:
            print(f"OpenRouter API error: {response.status_code} - {response.text}")
            return None
    except Exception as e:
        print(f"Failed to fetch response from OpenRouter: {e}")
        return None


def local_fallback_assessment(resume_text, target_role):
    """
    Local heuristic parser used when API requests fail or are unconfigured.
    """
    keyword_map = {
        "python": ["python", "py"],
        "flask": ["flask", "werkzeug"],
        "django": ["django"],
        "sql": ["sql", "sqlite", "mysql", "postgres", "database"],
        "machine learning": ["machine learning", "ml", "scikit-learn", "sklearn", "tensorflow", "pytorch"],
        "data analysis": ["pandas", "numpy", "matplotlib", "seaborn", "data analysis"],
        "communication": ["communication", "presentation", "teamwork", "leadership"],
        "cloud": ["aws", "azure", "gcp", "cloud", "docker", "kubernetes"],
        "javascript": ["javascript", "js", "html", "css", "react", "vue", "node"],
        "java": ["java", "spring", "springboot"],
        "c++": ["c++", "cpp", "c"]
    }
    
    text = resume_text.lower()
    extracted_skills = []
    for skill, tokens in keyword_map.items():
        if any(token in text for token in tokens):
            extracted_skills.append(skill)
            
    if not extracted_skills:
        extracted_skills = ["general software development"]
        
    # Default skills requirements for comparison
    requirements = ["python", "sql", "communication"]
    
    missing_skills = [req for req in requirements if req not in extracted_skills]
    
    fallback_urls = {
        "python": "Learn Python on Kaggle: https://www.kaggle.com/learn/python",
        "sql": "Learn SQL on Khan Academy: https://www.khanacademy.org/computing/computer-programming/sql",
        "machine learning": "Intro to Machine Learning on Kaggle: https://www.kaggle.com/learn/intro-to-machine-learning",
        "data analysis": "Data Analysis on FreeCodeCamp: https://www.freecodecamp.org/news/pandas-and-numpy-tutorial/",
        "communication": "Effective Communication Course on Coursera: https://www.coursera.org/learn/wharton-communication",
        "flask": "Flask Web Development on Real Python: https://realpython.com/flask-by-example-part-1-project-setup/",
        "javascript": "Learn Javascript on MDN: https://developer.mozilla.org/en-US/docs/Web/JavaScript",
        "cloud": "AWS Cloud Practitioner Essentials: https://aws.amazon.com/training/digital/aws-cloud-practitioner-essentials/"
    }
    
    recommendations = []
    for skill in missing_skills:
        rec = fallback_urls.get(skill, f"Practice {skill} through guided projects and online tutorials.")
        recommendations.append(rec)
        
    if not recommendations:
        recommendations = ["Continue building portfolio projects and review your weak areas."]
        
    return {
        "skills": extracted_skills,
        "missing_skills": missing_skills,
        "recommendations": recommendations
    }


if __name__ == "__main__":
    app = create_app()
    app.run(debug=True)
