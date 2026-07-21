import re
from collections import Counter
from datetime import datetime, timedelta, timezone

from flask import Flask, flash, jsonify, redirect, render_template, request, url_for, Response
from flask_login import LoginManager, current_user, login_required, login_user, logout_user
from sqlalchemy import func

from config import Config
from models import LogEntry, User, db

VALID_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
ALLOWED_UPLOAD_EXTENSIONS = {"txt", "log"}
LOG_PATTERN = re.compile(r"^(?P<timestamp>[^ ]+)\s+(?P<level>DEBUG|INFO|WARNING|ERROR|CRITICAL)\s+(?P<service>[^ ]+)\s+-\s+(?P<message>.+)$")


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)

    db.init_app(app)
    login_manager = LoginManager()
    login_manager.login_view = "login"
    login_manager.init_app(app)

    @login_manager.user_loader
    def load_user(user_id):
        return db.session.get(User, int(user_id))

    @app.route("/")
    @login_required
    def dashboard():
        logs = LogEntry.query.order_by(LogEntry.timestamp.desc()).limit(12).all()
        total_logs = LogEntry.query.count()
        error_count = LogEntry.query.filter(LogEntry.level.in_(["ERROR", "CRITICAL"])).count()
        services = LogEntry.query.with_entities(func.count(LogEntry.id)).scalar() or 0
        service_count = LogEntry.query.with_entities(LogEntry.service).distinct().count()
        return render_template("dashboard.html", logs=logs, total_logs=total_logs,
                               error_count=error_count, service_count=service_count, entries=services)

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if current_user.is_authenticated:
            return redirect(url_for("dashboard"))
        if request.method == "POST":
            user = User.query.filter_by(username=request.form.get("username", "").strip()).first()
            if user and user.check_password(request.form.get("password", "")):
                login_user(user)
                return redirect(url_for("dashboard"))
            flash("Invalid username or password.", "danger")
        return render_template("login.html")

    @app.route("/register", methods=["GET", "POST"])
    def register():
        if current_user.is_authenticated:
            return redirect(url_for("dashboard"))
        if request.method == "POST":
            username = request.form.get("username", "").strip()
            password = request.form.get("password", "")
            if len(username) < 3 or len(password) < 6:
                flash("Username must have 3+ characters and password must have 6+ characters.", "danger")
            elif User.query.filter_by(username=username).first():
                flash("That username is already taken.", "danger")
            else:
                user = User(username=username)
                user.set_password(password)
                db.session.add(user)
                db.session.commit()
                login_user(user)
                flash("Account created. You can now upload and analyze logs.", "success")
                return redirect(url_for("dashboard"))
        return render_template("register.html")

    @app.route("/logout")
    @login_required
    def logout():
        logout_user()
        return redirect(url_for("login"))

    @app.post("/logs")
    @login_required
    def create_log():
        payload = request.get_json(silent=True) or request.form
        level = str(payload.get("level", "INFO")).upper()
        service = str(payload.get("service", "")).strip()
        message = str(payload.get("message", "")).strip()
        if level not in VALID_LEVELS or not service or not message:
            return jsonify({"error": "level, service and message are required; level must be valid"}), 400
        entry = LogEntry(level=level, service=service, message=message, source=str(payload.get("source", "api")))
        db.session.add(entry)
        db.session.commit()
        return jsonify(entry.to_dict()), 201

    @app.post("/logs/import")
    @login_required
    def import_logs():
        upload = request.files.get("log_file")
        if not upload or not upload.filename:
            flash("Choose a .txt or .log file first.", "danger")
            return redirect(url_for("dashboard"))
        extension = upload.filename.rsplit(".", 1)[-1].lower() if "." in upload.filename else ""
        if extension not in ALLOWED_UPLOAD_EXTENSIONS:
            flash("Unsupported file. Upload only plain-text .txt or .log files.", "danger")
            return redirect(url_for("dashboard"))
        imported, skipped = 0, 0
        for raw_line in upload.stream.read().decode("utf-8", errors="replace").splitlines():
            match = LOG_PATTERN.match(raw_line.strip())
            if not match:
                skipped += 1
                continue
            try:
                timestamp = datetime.fromisoformat(match["timestamp"].replace("Z", "+00:00"))
            except ValueError:
                skipped += 1
                continue
            db.session.add(LogEntry(timestamp=timestamp, level=match["level"], service=match["service"],
                                    message=match["message"], source=upload.filename))
            imported += 1
        db.session.commit()
        flash(f"Imported {imported} log entries; skipped {skipped} malformed lines.", "success")
        return redirect(url_for("dashboard"))

    @app.get("/reports/download")
    @login_required
    def download_report():
        total = LogEntry.query.count()
        levels = {level: LogEntry.query.filter_by(level=level).count() for level in sorted(VALID_LEVELS)}
        errors = (LogEntry.query.filter(LogEntry.level.in_(["ERROR", "CRITICAL"])).order_by(LogEntry.timestamp.desc()).all())
        lines = ["LOGSCOPE ANALYSIS REPORT", "=" * 28, f"Total log entries: {total}", "", "LOG LEVEL SUMMARY"]
        lines.extend(f"{level}: {count}" for level, count in levels.items())
        lines.extend(["", "ERRORS AND CRITICAL EVENTS"])
        if errors:
            lines.extend(f"{entry.timestamp.isoformat()} | {entry.level} | {entry.service} | {entry.message}" for entry in errors)
        else:
            lines.append("No errors or critical events found.")
        report = "\n".join(lines) + "\n"
        return Response(report, mimetype="text/plain", headers={"Content-Disposition": "attachment; filename=logscope-report.txt"})

    @app.get("/api/analytics")
    @login_required
    def analytics():
        levels = {level: LogEntry.query.filter_by(level=level).count() for level in VALID_LEVELS}
        service_rows = (db.session.query(LogEntry.service, func.count(LogEntry.id))
                        .group_by(LogEntry.service).order_by(func.count(LogEntry.id).desc()).limit(6).all())
        start = datetime.now(timezone.utc) - timedelta(days=6)
        daily = Counter(entry.timestamp.strftime("%a") for entry in LogEntry.query.filter(LogEntry.timestamp >= start).all())
        days = [(start + timedelta(days=i)).strftime("%a") for i in range(7)]
        return jsonify({"levels": levels, "services": {name: count for name, count in service_rows},
                        "daily": {day: daily[day] for day in days}})

    @app.cli.command("seed")
    def seed():
        """Create a demo user and representative application logs."""
        if not User.query.filter_by(username="admin").first():
            user = User(username="admin")
            user.set_password("admin123")
            db.session.add(user)
        if not LogEntry.query.first():
            examples = [("INFO", "api-gateway", "Request completed in 126ms"), ("ERROR", "payments", "Payment provider timeout"),
                        ("WARNING", "worker", "Queue depth above threshold"), ("INFO", "auth", "User session refreshed"),
                        ("CRITICAL", "payments", "Database connection unavailable"), ("DEBUG", "api-gateway", "Cache hit for /health")]
            for index, (level, service, message) in enumerate(examples * 3):
                db.session.add(LogEntry(timestamp=datetime.now(timezone.utc) - timedelta(hours=index * 5), level=level, service=service, message=message, source="demo"))
        db.session.commit()
        print("Demo data ready. Login: admin / admin123")

    with app.app_context():
        db.create_all()
    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
