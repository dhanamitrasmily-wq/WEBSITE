import os
import re
import secrets
import sqlite3
import uuid
from datetime import datetime, timezone
from functools import wraps
from pathlib import Path

from flask import Flask, current_app, g, jsonify, render_template, request, send_from_directory, session
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename


BASE_DIR = Path(__file__).resolve().parent
ALLOWED_IMAGE_TYPES = {
    "image/jpeg": {".jpg", ".jpeg"},
    "image/png": {".png"},
    "image/gif": {".gif"},
    "image/webp": {".webp"},
}
PROFILE_FIELDS = {
    "name": (1, 60),
    "gender": (1, 20),
    "city": (1, 60),
    "profession": (1, 80),
    "education": (0, 80),
    "religion": (0, 60),
    "maritalStatus": (0, 30),
    "height": (0, 30),
    "about": (20, 500),
    "familyDetails": (0, 400),
    "partnerPreferences": (0, 400),
}
GENDERS = {"Woman", "Man", "Non-binary"}
MARITAL_STATUSES = {"", "Never married", "Divorced", "Widowed"}
STATUSES = {"accepted", "rejected", "withdrawn"}


def create_app(test_config=None):
    app = Flask(__name__, template_folder=str(BASE_DIR), static_folder=None)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("SECRET_KEY") or secrets.token_hex(32),
        DATABASE=str(BASE_DIR / "matrimony.db"),
        UPLOAD_FOLDER=str(BASE_DIR / "uploads"),
        MAX_CONTENT_LENGTH=4 * 1024 * 1024,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("SESSION_COOKIE_SECURE", "").lower() == "true",
    )
    if test_config:
        app.config.update(test_config)
    Path(app.config["UPLOAD_FOLDER"]).mkdir(parents=True, exist_ok=True)

    @app.before_request
    def enforce_csrf():
        if request.path.startswith("/api/") and request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            token = session.get("csrf_token")
            supplied = request.headers.get("X-CSRF-Token", "")
            if not token or not secrets.compare_digest(token, supplied):
                return jsonify(error="Your session expired. Refresh the page and try again."), 400

    @app.errorhandler(413)
    def request_too_large(_error):
        return jsonify(error="The upload is too large. Choose up to five photos, each no larger than 700 KB."), 413

    @app.errorhandler(sqlite3.IntegrityError)
    def database_conflict(error):
        current_app.logger.info("Rejected a database constraint violation: %s", error)
        return jsonify(error="That change conflicts with an existing account or request."), 409

    @app.get("/")
    def home():
        return render_template("index.html")

    @app.get("/<page>.html")
    def website_page(page):
        if page not in {"index", "register", "login", "profile", "matches", "connections", "contact"}:
            return render_template("index.html"), 404
        if page == "profile" and not session.get("user_id"):
            return render_template("login.html", next_url=f"/{page}.html")
        if page == "profile":
            return render_template("register.html")
        return render_template(f"{page}.html")

    @app.get("/css/<path:filename>")
    def css_file(filename):
        return send_from_directory(BASE_DIR / "css", filename)

    @app.get("/js/<path:filename>")
    def javascript_file(filename):
        return send_from_directory(BASE_DIR / "js", filename)

    @app.get("/images/<path:filename>")
    def image_file(filename):
        return send_from_directory(BASE_DIR / "images", filename)

    @app.get("/uploads/<path:filename>")
    def uploaded_image(filename):
        return send_from_directory(current_app.config["UPLOAD_FOLDER"], filename)

    @app.get("/api/auth/csrf")
    def csrf_token():
        session.setdefault("csrf_token", secrets.token_urlsafe(32))
        return jsonify(csrf_token=session["csrf_token"])

    @app.get("/api/auth/me")
    def current_user():
        user = user_for_session()
        return jsonify(user=user)

    @app.post("/api/auth/register")
    def register():
        data = request.form if request.form else request.get_json(silent=True) or {}
        email = clean_text(data.get("email"), 254).lower()
        password = str(data.get("password") or "")
        if not valid_email(email):
            return jsonify(error="Enter a valid email address."), 400
        if len(password) < 10 or len(password) > 256:
            return jsonify(error="Your password must be between 10 and 256 characters."), 400
        profile, error = validate_profile(data)
        if error:
            return jsonify(error=error), 400

        db = get_db()
        if db.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
            return jsonify(error="An account with that email already exists. Please log in."), 409
        photos, upload_error = save_uploaded_photos(request.files.getlist("photos"))
        if upload_error:
            return jsonify(error=upload_error), 400

        try:
            cursor = db.execute(
                "INSERT INTO users (email, password_hash, created_at) VALUES (?, ?, ?)",
                (email, generate_password_hash(password), utc_now()),
            )
            user_id = cursor.lastrowid
            profile_id = insert_profile(db, user_id, profile)
            insert_photos(db, profile_id, photos, profile.get("photo"))
            db.commit()
        except sqlite3.IntegrityError:
            db.rollback()
            remove_uploaded_photos(photos)
            return jsonify(error="An account with that email already exists. Please log in."), 409
        except Exception:
            db.rollback()
            remove_uploaded_photos(photos)
            current_app.logger.exception("Account registration failed")
            return jsonify(error="We could not create your account. Please try again."), 500

        session.clear()
        session["user_id"] = user_id
        session["csrf_token"] = secrets.token_urlsafe(32)
        return jsonify(user=user_for_session(), profile=get_profile(profile_id)), 201

    @app.post("/api/auth/login")
    def login():
        data = request.get_json(silent=True) or request.form
        email = clean_text(data.get("email"), 254).lower()
        password = str(data.get("password") or "")
        user = get_db().execute(
            "SELECT id, email, password_hash FROM users WHERE email = ?", (email,)
        ).fetchone()
        if not user or not check_password_hash(user["password_hash"], password):
            return jsonify(error="The email or password you entered is incorrect."), 401
        session.clear()
        session["user_id"] = user["id"]
        session["csrf_token"] = secrets.token_urlsafe(32)
        return jsonify(user=user_for_session())

    @app.post("/api/auth/logout")
    def logout():
        session.clear()
        return jsonify(message="You have been logged out.")

    @app.get("/api/profiles")
    def browse_profiles():
        current_id = session.get("user_id", -1)
        clauses = ["p.user_id != ?"]
        values = [current_id]
        query = clean_text(request.args.get("q"), 100)
        gender = clean_text(request.args.get("gender"), 20)
        location = clean_text(request.args.get("location") or request.args.get("city"), 60)
        education = clean_text(request.args.get("education"), 80)
        profession = clean_text(request.args.get("profession"), 80)
        if query:
            clauses.append("(p.name LIKE ? OR p.city LIKE ? OR p.profession LIKE ? OR p.education LIKE ? OR p.about LIKE ?)")
            values.extend([f"%{query}%"] * 5)
        for field, term in (("p.city", location), ("p.education", education), ("p.profession", profession)):
            if term:
                clauses.append(f"{field} LIKE ?")
                values.append(f"%{term}%")
        if gender in GENDERS:
            clauses.append("p.gender = ?")
            values.append(gender)
        try:
            minimum = max(18, int(request.args.get("age_min", "18")))
            maximum = min(100, int(request.args.get("age_max", "100")))
        except ValueError:
            return jsonify(error="Age filters must be whole numbers."), 400
        if minimum > maximum:
            return jsonify(error="Minimum age cannot exceed maximum age."), 400
        clauses.extend(("p.age >= ?", "p.age <= ?"))
        values.extend((minimum, maximum))
        rows = get_db().execute(
            "SELECT p.* FROM profiles p WHERE " + " AND ".join(clauses) + " ORDER BY p.created_at DESC",
            values,
        ).fetchall()
        return jsonify(profiles=[serialize_profile(row) for row in rows])

    @app.get("/api/profiles/<int:profile_id>")
    def profile_details(profile_id):
        profile = get_profile(profile_id)
        if not profile:
            return jsonify(error="That profile could not be found."), 404
        return jsonify(profile=profile)

    @app.get("/api/profiles/me")
    @login_required
    def my_profile():
        profile = get_db().execute("SELECT id FROM profiles WHERE user_id = ?", (session["user_id"],)).fetchone()
        return jsonify(profile=get_profile(profile["id"]) if profile else None)

    @app.post("/api/profiles")
    @login_required
    def create_profile():
        db = get_db()
        if db.execute("SELECT 1 FROM profiles WHERE user_id = ?", (session["user_id"],)).fetchone():
            return jsonify(error="Your profile already exists. Edit your existing profile instead."), 409
        profile, error = validate_profile(request.form)
        if error:
            return jsonify(error=error), 400
        photos, upload_error = save_uploaded_photos(request.files.getlist("photos"))
        if upload_error:
            return jsonify(error=upload_error), 400
        try:
            profile_id = insert_profile(db, session["user_id"], profile)
            insert_photos(db, profile_id, photos, profile.get("photo"))
            db.commit()
        except Exception:
            db.rollback()
            remove_uploaded_photos(photos)
            current_app.logger.exception("Profile creation failed")
            return jsonify(error="We could not save your profile. Please try again."), 500
        return jsonify(profile=get_profile(profile_id)), 201

    @app.put("/api/profiles/me")
    @login_required
    def update_profile():
        db = get_db()
        current = db.execute("SELECT id FROM profiles WHERE user_id = ?", (session["user_id"],)).fetchone()
        if not current:
            return jsonify(error="Create your profile before editing it."), 404
        profile, error = validate_profile(request.form)
        if error:
            return jsonify(error=error), 400
        new_photos, upload_error = save_uploaded_photos(request.files.getlist("photos"))
        if upload_error:
            return jsonify(error=upload_error), 400
        try:
            db.execute(
                """UPDATE profiles SET name = ?, gender = ?, age = ?, city = ?, profession = ?,
                   education = ?, religion = ?, marital_status = ?, height = ?, about = ?,
                   family_details = ?, partner_preferences = ?, updated_at = ? WHERE id = ?""",
                profile_values(profile) + (utc_now(), current["id"]),
            )
            if new_photos:
                old_paths = [
                    row["photo_url"] for row in db.execute(
                        "SELECT photo_url FROM profile_photos WHERE profile_id = ?", (current["id"],)
                    ).fetchall()
                    if row["photo_url"].startswith("/uploads/")
                ]
                db.execute("DELETE FROM profile_photos WHERE profile_id = ?", (current["id"],))
                insert_photos(db, current["id"], new_photos, profile.get("photo"))
            elif profile.get("photo"):
                old_paths = [
                    row["photo_url"] for row in db.execute(
                        "SELECT photo_url FROM profile_photos WHERE profile_id = ?", (current["id"],)
                    ).fetchall()
                    if row["photo_url"].startswith("/uploads/")
                ]
                db.execute("DELETE FROM profile_photos WHERE profile_id = ?", (current["id"],))
                insert_photos(db, current["id"], [], profile.get("photo"))
            else:
                old_paths = []
            db.commit()
        except Exception:
            db.rollback()
            remove_uploaded_photos(new_photos)
            current_app.logger.exception("Profile update failed")
            return jsonify(error="We could not update your profile. Please try again."), 500
        for old_path in old_paths:
            remove_uploaded_photos([old_path])
        return jsonify(profile=get_profile(current["id"]))

    @app.post("/api/connections")
    @login_required
    def send_connection_request():
        data = request.get_json(silent=True) or {}
        try:
            recipient_id = int(data.get("profile_id"))
        except (TypeError, ValueError):
            return jsonify(error="Choose a valid profile to connect with."), 400
        db = get_db()
        recipient = db.execute("SELECT user_id FROM profiles WHERE id = ?", (recipient_id,)).fetchone()
        own = db.execute("SELECT id FROM profiles WHERE user_id = ?", (session["user_id"],)).fetchone()
        if not recipient or not own or recipient["user_id"] == session["user_id"]:
            return jsonify(error="You cannot send a request to that profile."), 400
        existing = db.execute(
            "SELECT id, status FROM connection_requests WHERE requester_user_id = ? AND recipient_user_id = ?",
            (session["user_id"], recipient["user_id"]),
        ).fetchone()
        if existing:
            if existing["status"] in {"rejected", "withdrawn"}:
                db.execute(
                    "UPDATE connection_requests SET status = 'pending', updated_at = ? WHERE id = ?",
                    (utc_now(), existing["id"]),
                )
                db.commit()
                return jsonify(message="Your interest has been sent.", request_id=existing["id"])
            return jsonify(error="You have already sent a connection request to this profile."), 409
        reciprocal = db.execute(
            "SELECT status FROM connection_requests WHERE requester_user_id = ? AND recipient_user_id = ?",
            (recipient["user_id"], session["user_id"]),
        ).fetchone()
        if reciprocal and reciprocal["status"] in {"pending", "accepted"}:
            message = (
                "You are already connected with this profile."
                if reciprocal["status"] == "accepted"
                else "This profile has already sent you a connection request."
            )
            return jsonify(error=message), 409
        cursor = db.execute(
            """INSERT INTO connection_requests
               (requester_user_id, recipient_user_id, status, created_at, updated_at)
               VALUES (?, ?, 'pending', ?, ?)""",
            (session["user_id"], recipient["user_id"], utc_now(), utc_now()),
        )
        db.commit()
        return jsonify(message="Your interest has been sent.", request_id=cursor.lastrowid), 201

    @app.get("/api/connections")
    @login_required
    def list_connections():
        kind = request.args.get("type", "all")
        user_id = session["user_id"]
        requests = []
        if kind in {"all", "received"}:
            rows = get_db().execute(
                "SELECT * FROM connection_requests WHERE recipient_user_id = ? AND status != 'withdrawn' ORDER BY created_at DESC",
                (user_id,),
            ).fetchall()
            requests.extend(connection_item(row, "received") for row in rows)
        if kind in {"all", "sent"}:
            rows = get_db().execute(
                "SELECT * FROM connection_requests WHERE requester_user_id = ? AND status != 'withdrawn' ORDER BY created_at DESC",
                (user_id,),
            ).fetchall()
            requests.extend(connection_item(row, "sent") for row in rows)
        return jsonify(requests=requests)

    @app.put("/api/connections/<int:request_id>")
    @login_required
    def update_connection(request_id):
        data = request.get_json(silent=True) or {}
        status = data.get("status")
        if status not in STATUSES:
            return jsonify(error="Choose accept, reject, or withdraw for this request."), 400
        db = get_db()
        row = db.execute("SELECT * FROM connection_requests WHERE id = ?", (request_id,)).fetchone()
        if not row:
            return jsonify(error="That connection request no longer exists."), 404
        allowed = (
            status in {"accepted", "rejected"} and row["recipient_user_id"] == session["user_id"]
        ) or (status == "withdrawn" and row["requester_user_id"] == session["user_id"])
        if not allowed or row["status"] != "pending":
            return jsonify(error="You cannot change this connection request."), 403
        db.execute(
            "UPDATE connection_requests SET status = ?, updated_at = ? WHERE id = ?",
            (status, utc_now(), request_id),
        )
        db.commit()
        return jsonify(message="Connection request updated.", status=status)

    @app.route("/api/shortlist", methods=["GET", "POST"])
    @login_required
    def shortlist():
        db = get_db()
        if request.method == "GET":
            rows = db.execute(
                """SELECT p.* FROM shortlisted_profiles s JOIN profiles p ON p.id = s.profile_id
                   WHERE s.user_id = ? ORDER BY s.created_at DESC""",
                (session["user_id"],),
            ).fetchall()
            return jsonify(profiles=[serialize_profile(row) for row in rows])
        data = request.get_json(silent=True) or {}
        try:
            profile_id = int(data.get("profile_id"))
        except (TypeError, ValueError):
            return jsonify(error="Choose a valid profile to shortlist."), 400
        profile = db.execute("SELECT user_id FROM profiles WHERE id = ?", (profile_id,)).fetchone()
        own = db.execute("SELECT id FROM profiles WHERE user_id = ?", (session["user_id"],)).fetchone()
        if not profile or not own or profile["user_id"] == session["user_id"]:
            return jsonify(error="You cannot shortlist that profile."), 400
        saved = db.execute(
            "SELECT 1 FROM shortlisted_profiles WHERE user_id = ? AND profile_id = ?",
            (session["user_id"], profile_id),
        ).fetchone()
        if saved:
            db.execute(
                "DELETE FROM shortlisted_profiles WHERE user_id = ? AND profile_id = ?",
                (session["user_id"], profile_id),
            )
            action = "removed"
        else:
            db.execute(
                "INSERT INTO shortlisted_profiles (user_id, profile_id, created_at) VALUES (?, ?, ?)",
                (session["user_id"], profile_id, utc_now()),
            )
            action = "added"
        db.commit()
        return jsonify(action=action)

    @app.get("/api/messages")
    @login_required
    def list_messages():
        user_id = session["user_id"]
        accepted = get_db().execute(
            """SELECT * FROM connection_requests WHERE status = 'accepted'
               AND (requester_user_id = ? OR recipient_user_id = ?) ORDER BY updated_at DESC""",
            (user_id, user_id),
        ).fetchall()
        threads = []
        for connection in accepted:
            other_id = connection["recipient_user_id"] if connection["requester_user_id"] == user_id else connection["requester_user_id"]
            other = get_db().execute(
                "SELECT id FROM profiles WHERE user_id = ?", (other_id,)
            ).fetchone()
            if not other:
                continue
            profile = get_profile(other["id"])
            messages = get_db().execute(
                """SELECT sender_user_id, receiver_user_id, body, created_at FROM messages
                   WHERE connection_id = ?
                     AND ((sender_user_id = ? AND receiver_user_id = ?)
                       OR (sender_user_id = ? AND receiver_user_id = ?))
                   ORDER BY created_at, id""",
                (connection["id"], user_id, other_id, other_id, user_id),
            ).fetchall()
            profile["connection_id"] = connection["id"]
            profile["messages"] = [
                {
                    "text": message["body"],
                    "sent_at": message["created_at"],
                    "mine": message["sender_user_id"] == user_id,
                }
                for message in messages
            ]
            threads.append(profile)
        return jsonify(threads=threads)

    @app.post("/api/messages")
    @login_required
    def send_message():
        data = request.get_json(silent=True) or {}
        try:
            connection_id = int(data.get("connection_id"))
        except (TypeError, ValueError):
            return jsonify(error="Choose a valid accepted connection."), 400
        body = clean_text(data.get("message"), 500)
        if len(body) < 1:
            return jsonify(error="Write a message before sending."), 400
        db = get_db()
        connection = db.execute(
            """SELECT id, requester_user_id, recipient_user_id
               FROM connection_requests WHERE id = ? AND status = 'accepted'
               AND (requester_user_id = ? OR recipient_user_id = ?)""",
            (connection_id, session["user_id"], session["user_id"]),
        ).fetchone()
        if not connection:
            return jsonify(error="Messages are available only for accepted connections."), 403
        receiver_user_id = (
            connection["recipient_user_id"]
            if connection["requester_user_id"] == session["user_id"]
            else connection["requester_user_id"]
        )
        db.execute(
            """INSERT INTO messages
               (connection_id, sender_user_id, receiver_user_id, body, created_at)
               VALUES (?, ?, ?, ?, ?)""",
            (connection_id, session["user_id"], receiver_user_id, body, utc_now()),
        )
        db.commit()
        return jsonify(message="Your message has been sent."), 201

    @app.post("/api/contact")
    def contact():
        data = request.get_json(silent=True) or {}
        name = clean_text(data.get("name"), 80)
        email = clean_text(data.get("email"), 120).lower()
        subject = clean_text(data.get("subject"), 80)
        message = clean_text(data.get("message"), 1000)
        if not name or not valid_email(email) or not subject or len(message) < 10:
            return jsonify(error="Complete each field with a valid email and a message of at least 10 characters."), 400
        get_db().execute(
            "INSERT INTO contact_messages (name, email, subject, body, created_at) VALUES (?, ?, ?, ?, ?)",
            (name, email, subject, message, utc_now()),
        )
        get_db().commit()
        return jsonify(message="Thanks for reaching out. Your message has been saved."), 201

    @app.teardown_appcontext
    def close_db(_error=None):
        db = g.pop("db", None)
        if db is not None:
            db.close()

    with app.app_context():
        initialize_database()

    return app


def initialize_database():
    db = get_db()
    db.executescript(
        """
        PRAGMA foreign_keys = ON;
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT NOT NULL UNIQUE COLLATE NOCASE,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS profiles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
            is_demo INTEGER NOT NULL DEFAULT 0 CHECK (is_demo IN (0, 1)),
            name TEXT NOT NULL,
            gender TEXT NOT NULL CHECK (gender IN ('Woman', 'Man', 'Non-binary')),
            age INTEGER NOT NULL CHECK (age BETWEEN 18 AND 100),
            city TEXT NOT NULL,
            profession TEXT NOT NULL,
            education TEXT NOT NULL DEFAULT '',
            religion TEXT NOT NULL DEFAULT '',
            marital_status TEXT NOT NULL DEFAULT '',
            height TEXT NOT NULL DEFAULT '',
            about TEXT NOT NULL,
            family_details TEXT NOT NULL DEFAULT '',
            partner_preferences TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS profile_photos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            profile_id INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
            photo_url TEXT NOT NULL,
            position INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE(profile_id, position)
        );
        CREATE TABLE IF NOT EXISTS connection_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            requester_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            recipient_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            status TEXT NOT NULL CHECK (status IN ('pending', 'accepted', 'rejected', 'withdrawn')),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE(requester_user_id, recipient_user_id),
            CHECK (requester_user_id != recipient_user_id)
        );
        CREATE TABLE IF NOT EXISTS shortlisted_profiles (
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            profile_id INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
            created_at TEXT NOT NULL,
            PRIMARY KEY (user_id, profile_id)
        );
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            connection_id INTEGER NOT NULL REFERENCES connection_requests(id) ON DELETE CASCADE,
            sender_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            receiver_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            body TEXT NOT NULL CHECK (length(body) BETWEEN 1 AND 500),
            created_at TEXT NOT NULL,
            CHECK (sender_user_id != receiver_user_id)
        );
        CREATE TABLE IF NOT EXISTS contact_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL,
            subject TEXT NOT NULL,
            body TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_profiles_city ON profiles(city);
        CREATE INDEX IF NOT EXISTS idx_profiles_age ON profiles(age);
        CREATE INDEX IF NOT EXISTS idx_requests_recipient ON connection_requests(recipient_user_id, status);
        CREATE INDEX IF NOT EXISTS idx_requests_requester ON connection_requests(requester_user_id, status);
        CREATE INDEX IF NOT EXISTS idx_messages_connection_time ON messages(connection_id, created_at, id);
        """
    )
    message_columns = {
        row["name"] for row in db.execute("PRAGMA table_info(messages)").fetchall()
    }
    if "receiver_user_id" not in message_columns:
        db.execute(
            "ALTER TABLE messages ADD COLUMN receiver_user_id INTEGER REFERENCES users(id) ON DELETE CASCADE"
        )
        db.execute(
            """UPDATE messages
               SET receiver_user_id = (
                   SELECT CASE
                       WHEN messages.sender_user_id = connection_requests.requester_user_id
                       THEN connection_requests.recipient_user_id
                       ELSE connection_requests.requester_user_id
                   END
                   FROM connection_requests
                   WHERE connection_requests.id = messages.connection_id
               )"""
        )
    profile_columns = {
        row["name"] for row in db.execute("PRAGMA table_info(profiles)").fetchall()
    }
    if "is_demo" not in profile_columns:
        db.execute(
            "ALTER TABLE profiles ADD COLUMN is_demo INTEGER NOT NULL DEFAULT 0 CHECK (is_demo IN (0, 1))"
        )
    db.commit()


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
        g.db.execute("PRAGMA busy_timeout = 5000")
    return g.db


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            return jsonify(error="Please log in to continue.", login_required=True), 401
        return view(*args, **kwargs)

    return wrapped


def clean_text(value, maximum):
    return str(value or "").strip()[:maximum]


def valid_email(email):
    return len(email) <= 254 and re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) is not None


def validate_profile(data):
    consent = data.get("consent")
    if consent is not True and consent not in ("on", "true"):
        return None, "Please confirm you are at least 18 and agree to share your profile."
    profile = {}
    for field, (minimum, maximum) in PROFILE_FIELDS.items():
        value = clean_text(data.get(field), maximum)
        if len(value) < minimum:
            return None, f"Please enter {field.replace('_', ' ')} with at least {minimum} characters."
        profile[field] = value
    if profile["gender"] not in GENDERS:
        return None, "Choose a valid gender."
    try:
        profile["age"] = int(data.get("age"))
    except (TypeError, ValueError):
        return None, "Age must be a whole number between 18 and 100."
    if not 18 <= profile["age"] <= 100:
        return None, "Age must be a whole number between 18 and 100."
    profile["maritalStatus"] = clean_text(data.get("maritalStatus"), 30)
    if profile["maritalStatus"] not in MARITAL_STATUSES:
        return None, "Choose a valid marital status."
    photo_url = clean_text(data.get("photo"), 500)
    if photo_url and not photo_url.startswith(("https://", "http://")):
        return None, "Photo URLs must start with http:// or https://."
    profile["photo"] = photo_url
    return profile, None


def profile_values(profile):
    return (
        profile["name"],
        profile["gender"],
        profile["age"],
        profile["city"],
        profile["profession"],
        profile["education"],
        profile["religion"],
        profile["maritalStatus"],
        profile["height"],
        profile["about"],
        profile["familyDetails"],
        profile["partnerPreferences"],
    )


def insert_profile(db, user_id, profile):
    now = utc_now()
    cursor = db.execute(
        """INSERT INTO profiles
           (user_id, name, gender, age, city, profession, education, religion, marital_status,
            height, about, family_details, partner_preferences, created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (user_id,) + profile_values(profile) + (now, now),
    )
    return cursor.lastrowid


def insert_photos(db, profile_id, uploads, photo_url):
    photos = [f"/uploads/{name}" for name in uploads]
    if not photos and photo_url:
        photos.append(photo_url)
    for position, url in enumerate(photos):
        db.execute(
            "INSERT INTO profile_photos (profile_id, photo_url, position, created_at) VALUES (?, ?, ?, ?)",
            (profile_id, url, position, utc_now()),
        )


def save_uploaded_photos(files):
    uploads = [photo for photo in files if photo and photo.filename]
    if len(uploads) > 5:
        return [], "Choose no more than five profile photos."
    saved = []
    try:
        for photo in uploads:
            extension = Path(secure_filename(photo.filename)).suffix.lower()
            if extension not in {suffix for extensions in ALLOWED_IMAGE_TYPES.values() for suffix in extensions}:
                raise ValueError("Choose JPEG, PNG, GIF, or WebP image files only.")
            if photo.mimetype not in ALLOWED_IMAGE_TYPES:
                raise ValueError("Choose JPEG, PNG, GIF, or WebP image files only.")
            content = photo.read(700 * 1024 + 1)
            if len(content) > 700 * 1024:
                raise ValueError("Each photo must be no larger than 700 KB.")
            if not valid_image_signature(content, photo.mimetype):
                raise ValueError("One of the selected files is not a valid image.")
            filename = f"{uuid.uuid4().hex}{extension}"
            destination = Path(current_app.config["UPLOAD_FOLDER"]) / filename
            destination.write_bytes(content)
            saved.append(filename)
    except (OSError, ValueError) as error:
        remove_uploaded_photos(saved)
        return [], str(error)
    return saved, None


def valid_image_signature(content, mimetype):
    if mimetype == "image/jpeg":
        return content.startswith(b"\xff\xd8\xff")
    if mimetype == "image/png":
        return content.startswith(b"\x89PNG\r\n\x1a\n")
    if mimetype == "image/gif":
        return content.startswith((b"GIF87a", b"GIF89a"))
    if mimetype == "image/webp":
        return len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"WEBP"
    return False


def remove_uploaded_photos(filenames):
    for filename in filenames:
        path = Path(filename)
        if path.name == filename:
            (Path(current_app.config["UPLOAD_FOLDER"]) / filename).unlink(missing_ok=True)
        elif filename.startswith("/uploads/"):
            (Path(current_app.config["UPLOAD_FOLDER"]) / path.name).unlink(missing_ok=True)


def serialize_profile(row):
    profile = dict(row)
    photos = get_db().execute(
        "SELECT photo_url FROM profile_photos WHERE profile_id = ? ORDER BY position",
        (profile["id"],),
    ).fetchall()
    profile["photos"] = [photo["photo_url"] for photo in photos]
    profile["photo"] = profile["photos"][0] if profile["photos"] else ""
    profile["maritalStatus"] = profile.pop("marital_status")
    profile["familyDetails"] = profile.pop("family_details")
    profile["partnerPreferences"] = profile.pop("partner_preferences")
    profile.pop("user_id", None)
    return profile


def get_profile(profile_id):
    row = get_db().execute("SELECT * FROM profiles WHERE id = ?", (profile_id,)).fetchone()
    return serialize_profile(row) if row else None


def user_for_session():
    user_id = session.get("user_id")
    if not user_id:
        return None
    row = get_db().execute(
        """SELECT u.id, u.email, p.id AS profile_id FROM users u
           LEFT JOIN profiles p ON p.user_id = u.id WHERE u.id = ?""",
        (user_id,),
    ).fetchone()
    if not row:
        session.clear()
        return None
    return {"id": row["id"], "email": row["email"], "has_profile": row["profile_id"] is not None}


def connection_item(row, direction):
    user_id = session["user_id"]
    profile_user_id = row["requester_user_id"] if direction == "received" else row["recipient_user_id"]
    profile = get_db().execute("SELECT id FROM profiles WHERE user_id = ?", (profile_user_id,)).fetchone()
    return {
        "id": row["id"],
        "status": row["status"],
        "direction": direction,
        "profile": get_profile(profile["id"]) if profile else None,
    }


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


app = create_app()


if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG", "").lower() == "true")
