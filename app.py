# app.py
import os
import sqlite3
import uuid
import threading
import socket
import sqlite3, random, smtplib
from datetime import datetime, timedelta
from random import randint
import smtplib
from datetime import datetime
from email.message import EmailMessage
from dotenv import load_dotenv
load_dotenv()

from flask import (
    Flask, render_template, request, redirect, url_for, jsonify,
    flash, session, send_from_directory, Response, current_app
)
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from flask import request, render_template, redirect, url_for, flash, session

# ---------- CONFIG ----------
app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change_this_for_prod")

UPLOAD_FOLDER = os.environ.get("UPLOAD_FOLDER", "uploads")
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
if not os.path.exists(UPLOAD_FOLDER):
    os.makedirs(UPLOAD_FOLDER, exist_ok=True)

# Email config (use environment variables on Render / production)
EMAIL_ADDRESS = os.environ.get("EMAIL_ADDRESS", "")
EMAIL_PASSWORD = os.environ.get("EMAIL_PASSWORD", "")
EMAIL_HOST = os.environ.get("EMAIL_HOST", "smtp.gmail.com")
EMAIL_PORT = int(os.environ.get("EMAIL_PORT", 587))
EMAIL_USE_TLS = os.environ.get("EMAIL_USE_TLS", "1") in ("1", "true", "True")

# ---------- DATABASE TABLE CREATION ----------
def init_db():
    con = get_db()
    cur = con.cursor()

    # USERS TABLE
    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT,
            email TEXT UNIQUE,
            password_hash TEXT,
            role TEXT,
            is_verified INTEGER DEFAULT 0,
            created_at TEXT
        )
    """)

    # OTP TABLE
    cur.execute("""
        CREATE TABLE IF NOT EXISTS otps (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            code TEXT,
            purpose TEXT,
            expires_at TEXT,
            created_at TEXT
        )
    """)

    # PROJECTS TABLE
    cur.execute("""
        CREATE TABLE IF NOT EXISTS projects (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id TEXT,
            title TEXT,
            description TEXT,
            department TEXT,
            guide TEXT,
            created_by INTEGER,
            team_members TEXT,
            status TEXT DEFAULT 'Not Started',
            created_at TEXT
        )
    """)

    # PROGRESS TABLE
    cur.execute("""
        CREATE TABLE IF NOT EXISTS progress (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER,
            milestone TEXT,
            status TEXT,
            note TEXT,
            updated_on TEXT
        )
    """)

    # REPORTS TABLE
    cur.execute("""
        CREATE TABLE IF NOT EXISTS reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER,
            filename TEXT,
            filepath TEXT,
            submitted_on TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # EVALUATIONS TABLE
    cur.execute("""
        CREATE TABLE IF NOT EXISTS evaluations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER,
            evaluator_id INTEGER,
            marks INTEGER,
            remarks TEXT,
            evaluated_on TEXT
        )
    """)

    # ACTIVITY TABLE
    cur.execute("""
        CREATE TABLE IF NOT EXISTS activity (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER,
            type TEXT,
            message TEXT,
            created_on TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)

    con.commit()
    con.close()

# ---------- DB helpers ----------
DB_PATH = os.environ.get("DB_PATH", "database.db")

def get_db():
    # use a fresh connection per request / call (sqlite)
    con = sqlite3.connect(DB_PATH, timeout=30, check_same_thread=False)
    con.row_factory = sqlite3.Row
    return con

# ---------- Make user available in all templates ----------
@app.context_processor
def inject_user():
    return {'user': current_user()}

# ---------- Activity logger ----------
def log_activity(project_id, typ, message):
    try:
        con = get_db(); cur = con.cursor()
        cur.execute("INSERT INTO activity (project_id, type, message, created_on) VALUES (?, ?, ?, ?)",
                    (project_id, typ, message, datetime.utcnow().isoformat()))
        con.commit(); con.close()
    except Exception:
        app.logger.exception("Failed to log activity")

# ---------- Progress stats ----------
def project_progress_stats(proj_id):
    con = get_db(); cur = con.cursor()
    try:
        cur.execute("SELECT COUNT(*) as total FROM progress WHERE project_id = ?", (proj_id,))
        row = cur.fetchone(); total = row['total'] if row else 0
        cur.execute("SELECT COUNT(*) as done FROM progress WHERE project_id = ? AND status = 'completed'", (proj_id,))
        row2 = cur.fetchone(); done = row2['done'] if row2 else 0
    finally:
        con.close()
    percent = int((done/total)*100) if total else 0
    return {'total': total, 'done': done, 'percent': percent}

def generate_otp():
    return str(random.randint(100000, 999999))


# ---------- Auth helpers ----------
def login_user(user_row):
    session['user_id'] = user_row['id']
    session['user_email'] = user_row['email']
    session['user_role'] = user_row.get('role') if isinstance(user_row, dict) else user_row['role']

def logout_user():
    session.pop('user_id', None)
    session.pop('user_email', None)
    session.pop('user_role', None)

def current_user():
    uid = session.get('user_id')
    if not uid:
        return None
    con = get_db(); cur = con.cursor()
    cur.execute("SELECT * FROM users WHERE id = ?", (uid,))
    user = cur.fetchone()
    con.close()
    return user

def role_required(role):
    def decorator(fn):
        from functools import wraps
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = current_user()
            if not user:
                flash("Login required", "error")
                return redirect(url_for("login", next=request.path))
            # admin always allowed
            if user['role'] != role and user['role'] != 'admin':
                flash("Access denied", "error")
                return redirect(url_for("home"))
            return fn(*args, **kwargs)
        return wrapper
    return decorator

# ---------- Static file serve for uploads (download) ----------
@app.route('/uploads/<path:filename>')
def uploaded_file(filename):
    return send_from_directory(os.path.abspath(app.config['UPLOAD_FOLDER']), filename, as_attachment=True)

# ---------- HOME ----------
@app.route("/")
def home():
    user = current_user()

    # If user is NOT logged in → show public landing page
    if user is None:
        return render_template("public_home.html")

    con = get_db()
    cur = con.cursor()

    # -------------------------------
    # STUDENT DASHBOARD
    # -------------------------------
    if user["role"] == "student":
        # Show only projects created by this student
        cur.execute("""
            SELECT * FROM projects 
            WHERE created_by = ?
            ORDER BY created_at DESC
        """, (user["id"],))
        projects = cur.fetchall()

    # -------------------------------
    # FACULTY DASHBOARD
    # -------------------------------
    elif user["role"] == "faculty":
        # Show only projects GUIDED by this faculty
        cur.execute("""
            SELECT * FROM projects
            WHERE guide = ?
            ORDER BY created_at DESC
        """, (user["name"],))
        projects = cur.fetchall()

    # -------------------------------
    # ADMIN DASHBOARD
    # -------------------------------
    else:
        # Admin sees ALL projects
        cur.execute("SELECT * FROM projects ORDER BY created_at DESC")
        projects = cur.fetchall()

    # Recent activity for dashboard
    cur.execute("""
        SELECT a.*, p.project_id AS pid, p.title AS ptitle
        FROM activity a LEFT JOIN projects p ON a.project_id = p.id
        ORDER BY created_on DESC LIMIT 6
    """)
    recent_activity = cur.fetchall()

    con.close()

    return render_template("index.html",
                           projects=projects,
                           recent_activity=recent_activity,
                           user=user)
# ---------- AUTH: register ----------
@app.route("/auth/register", methods=["GET", "POST"])
def register():
    if request.method == "GET":
        return render_template("register.html")

    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")
    role = request.form.get("role", "student")

    if not email or not password:
        flash("Email and password required", "error")
        return redirect(url_for("register"))

    pwd_hash = generate_password_hash(password)

    con = get_db()
    cur = con.cursor()

    try:
        cur.execute(
            "INSERT INTO users (name, email, password_hash, role, created_at) VALUES (?, ?, ?, ?, ?)",
            (name, email, pwd_hash, role, datetime.utcnow().isoformat())
        )
        con.commit()
        con.close()

        flash("Account created successfully! Please login.", "success")
        return redirect(url_for("login"))

    except sqlite3.IntegrityError:
        con.close()
        flash("Email already registered", "error")
        return redirect(url_for("register"))
# ---------- AUTH: login ----------
@app.route("/auth/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        return render_template("login.html")

    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    con = get_db()
    cur = con.cursor()
    cur.execute("SELECT * FROM users WHERE email = ?", (email,))
    user = cur.fetchone()
    con.close()

    if not user or not check_password_hash(user["password_hash"], password):
        flash("Invalid email or password", "error")
        return redirect(url_for("login"))

    login_user(user)
    flash("Logged in successfully!", "success")
    return redirect(url_for("home"))


# ---------- AUTH: forgot password ----------
@app.route("/auth/forgot", methods=["GET", "POST"])
def forgot_password():
    if request.method == "GET":
        return render_template("forgot_password.html")
    email = request.form.get("email", "").strip().lower()
    con = get_db(); cur = con.cursor()
    cur.execute("SELECT * FROM users WHERE email = ?", (email,))
    user = cur.fetchone()
    if not user:
        con.close(); flash("Email not registered", "error"); return redirect(url_for("forgot_password"))
    otp = generate_otp()
    expires = (datetime.utcnow() + timedelta(minutes=10)).isoformat()
    cur.execute("INSERT INTO otps (user_id, code, purpose, expires_at, created_at) VALUES (?, ?, ?, ?, ?)",
                (user['id'], otp, 'reset_password', expires, datetime.utcnow().isoformat()))
    con.commit(); con.close()
    send_email(email, "Password reset code", f"Your password reset code: {otp}\nValid 10 minutes.")
    flash("Password reset OTP sent to your email", "success")
    return redirect(url_for("verify_otp", user_id=user['id'], purpose='reset_password'))

# ---------- AUTH: reset password ----------
@app.route("/auth/reset-password", methods=["GET", "POST"])
def reset_password():
    user_id = request.args.get("user_id") or request.form.get("user_id")
    otp_code = request.args.get("otp_code") or request.form.get("otp_code")
    if request.method == "GET":
        return render_template("reset_password.html", user_id=user_id, otp_code=otp_code)
    password = request.form.get("password", "")
    confirm = request.form.get("confirm", "")
    if not password or password != confirm:
        flash("Passwords must match", "error"); return redirect(url_for("reset_password", user_id=user_id, otp_code=otp_code))
    con = get_db(); cur = con.cursor()
    cur.execute("SELECT * FROM otps WHERE user_id = ? AND code = ? AND purpose = ? ORDER BY created_at DESC LIMIT 1",
                (user_id, otp_code, 'reset_password'))
    row = cur.fetchone()
    if not row or (row['expires_at'] and datetime.fromisoformat(row['expires_at']) < datetime.utcnow()):
        con.close(); flash("Invalid or expired OTP", "error"); return redirect(url_for("forgot_password"))
    pwd_hash = generate_password_hash(password)
    cur.execute("UPDATE users SET password_hash = ? WHERE id = ?", (pwd_hash, user_id))
    con.commit(); con.close()
    flash("Password reset successfully — please login", "success")
    return redirect(url_for("login"))

# ---------- AUTH: logout ----------
@app.route("/auth/logout")
def logout():
    # strong logout: clear entire session
    session.clear()
    flash("Logged out", "success")
    return redirect(url_for("home"))

# ---------- Project registration (Level-1) ----------
@app.route("/register_project", methods=["POST"])
def register_project():
    user = current_user()

    title = request.form.get("title", "").strip()
    team = request.form.get("team", "")
    guide = request.form.get("guide", "")
    department = request.form.get("department", "")

    created_by = user["id"]   # <<< STORE OWNER OF PROJECT

    if not title:
        flash("Title is required", "error")
        return redirect(url_for('home'))

    project_id = "PRJ-" + uuid.uuid4().hex[:8].upper()

    con = get_db(); cur = con.cursor()
    cur.execute("""
        INSERT INTO projects (project_id, title, department, guide, created_by, team_members)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (project_id, title, department, guide, created_by, team))
    con.commit()
    new_id = cur.lastrowid
    con.close()

    log_activity(new_id, 'project_created', f"Project '{title}' registered.")

    flash("Project registered successfully", "success")
    return redirect(url_for('home'))
# ---------- API projects ----------
@app.route("/api/projects")
def api_projects():
    con = get_db(); cur = con.cursor()
    cur.execute("SELECT * FROM projects ORDER BY created_at DESC")
    rows = [dict(r) for r in cur.fetchall()]; con.close()
    return jsonify(rows)

# ---------- Project detail ----------
@app.route("/project/<int:proj_id>")
def project_detail(proj_id):
    con = get_db(); cur = con.cursor()
    cur.execute("SELECT * FROM projects WHERE id = ?", (proj_id,))
    project = cur.fetchone()
    if not project:
        con.close(); return "Project not found", 404
    cur.execute("SELECT * FROM progress WHERE project_id = ? ORDER BY updated_on DESC", (proj_id,))
    progress = cur.fetchall()
    cur.execute("SELECT * FROM reports WHERE project_id = ? ORDER BY submitted_on DESC", (proj_id,))
    reports = cur.fetchall()
    cur.execute("SELECT * FROM evaluations WHERE project_id = ? ORDER BY evaluated_on DESC LIMIT 1", (proj_id,))
    evaluation = cur.fetchone()
    stats = project_progress_stats(proj_id)
    con.close()
    return render_template("project_detail.html",
                           project=project, progress=progress, reports=reports,
                           evaluation=evaluation, stats=stats)

# ---------- Add progress (AJAX) ----------
@app.route("/project/<int:proj_id>/progress/add", methods=["POST"])
def add_progress(proj_id):
    milestone = request.form.get("milestone", "").strip()
    status = request.form.get("status", "pending")
    note = request.form.get("note", "").strip()
    if not milestone:
        return jsonify({"success": False, "error": "Milestone is required"}), 400
    con = get_db(); cur = con.cursor()
    now = datetime.utcnow().isoformat()
    cur.execute("""
        INSERT INTO progress (project_id, milestone, status, note, updated_on)
        VALUES (?, ?, ?, ?, ?)
    """, (proj_id, milestone, status, note, now))
    con.commit(); pid = cur.lastrowid
    cur.execute("SELECT * FROM progress WHERE id = ?", (pid,))
    new_row = cur.fetchone(); con.close()
    log_activity(proj_id, 'progress', f"Milestone added: {milestone}")
    return jsonify({"success": True, "progress": dict(new_row)}), 201

# ---------- Upload report ----------
@app.route("/project/<int:proj_id>/report/upload", methods=["POST"])
def upload_report(proj_id):
    if "report" not in request.files:
        flash("No file uploaded", "error"); return redirect(request.referrer or url_for('project_detail', proj_id=proj_id))
    file = request.files["report"]
    if file.filename == "":
        flash("File name cannot be empty", "error"); return redirect(request.referrer or url_for('project_detail', proj_id=proj_id))
    filename = secure_filename(file.filename)
    unique_name = f"{uuid.uuid4().hex[:8]}_{filename}"
    save_path = os.path.join(app.config['UPLOAD_FOLDER'], unique_name)
    file.save(save_path)
    con = get_db(); cur = con.cursor()
    cur.execute("INSERT INTO reports (project_id, filename, filepath, submitted_on) VALUES (?, ?, ?, ?)", (proj_id, filename, save_path, datetime.utcnow().isoformat()))
    con.commit(); con.close()
    log_activity(proj_id, 'report', f"Report uploaded: {filename}")
    flash("Report uploaded successfully", "success")
    return redirect(url_for("project_detail", proj_id=proj_id))

# ---------- Evaluate project ----------
@app.route("/project/<int:proj_id>/evaluate", methods=["POST"])
@role_required('faculty')
def evaluate_project(proj_id):
    marks = request.form.get("marks")
    remarks = request.form.get("remarks", "")
    if not marks:
        flash("Marks are required", "error"); return redirect(request.referrer or url_for('project_detail', proj_id=proj_id))
    con = get_db(); cur = con.cursor()
    now = datetime.utcnow().isoformat()
    cur.execute("INSERT INTO evaluations (project_id, evaluator_id, marks, remarks, evaluated_on) VALUES (?, ?, ?, ?, ?)",
                (proj_id, None, int(marks), remarks, now))
    cur.execute("UPDATE projects SET status = 'Evaluated' WHERE id = ?", (proj_id,))
    con.commit(); con.close()
    log_activity(proj_id, 'evaluation', f"Project evaluated: {marks} marks")
    flash("Evaluation submitted", "success")
    return redirect(url_for("project_detail", proj_id=proj_id))

# ---------- Update status ----------
@app.route("/project/<int:proj_id>/status/update", methods=["POST"])
def update_status(proj_id):
    new_status = request.form.get("status")
    con = get_db(); cur = con.cursor()
    cur.execute("UPDATE projects SET status = ? WHERE id = ?", (new_status, proj_id))
    con.commit(); con.close()
    log_activity(proj_id, 'status', f"Status changed to {new_status}")
    flash("Status updated", "success")
    return redirect(url_for("project_detail", proj_id=proj_id))

# ---------- Delete progress ----------
@app.route("/progress/<int:pid>/delete", methods=["POST"])
def delete_progress(pid):
    con = get_db(); cur = con.cursor()
    cur.execute("SELECT project_id, milestone FROM progress WHERE id = ?", (pid,))
    row = cur.fetchone()
    if not row:
        con.close(); flash("Progress not found", "error"); return redirect(request.referrer or url_for('home'))
    project_id = row['project_id']
    cur.execute("DELETE FROM progress WHERE id = ?", (pid,))
    con.commit(); con.close()
    log_activity(project_id, 'progress', f"Milestone deleted: {row['milestone']}")
    flash("Milestone deleted", "success")
    return redirect(request.referrer or url_for('project_detail', proj_id=project_id))

# ---------- Delete report ----------
@app.route("/report/<int:rid>/delete", methods=["POST"])
def delete_report(rid):
    con = get_db(); cur = con.cursor()
    cur.execute("SELECT project_id, filename, filepath FROM reports WHERE id = ?", (rid,))
    r = cur.fetchone()
    if not r:
        con.close(); flash("Report not found", "error"); return redirect(request.referrer or url_for('home'))
    project_id = r['project_id']
    try:
        if r['filepath'] and os.path.exists(r['filepath']):
            os.remove(r['filepath'])
    except Exception:
        app.logger.exception("Could not remove file")
    cur.execute("DELETE FROM reports WHERE id = ?", (rid,))
    con.commit(); con.close()
    log_activity(project_id, 'report', f"Report deleted: {r['filename']}")
    flash("Report deleted", "success")
    return redirect(request.referrer or url_for('project_detail', proj_id=project_id))

#---------- Delete project ----------
@app.route("/project/<int:proj_id>/delete", methods=["POST"])
def delete_project(proj_id):
    con = get_db(); cur = con.cursor()
    cur.execute("SELECT filepath FROM reports WHERE project_id = ?", (proj_id,))
    rows = cur.fetchall()
    for rr in rows:
        try:
            if rr['filepath'] and os.path.exists(rr['filepath']):
                os.remove(rr['filepath'])
        except Exception:
            pass
    cur.execute("DELETE FROM progress WHERE project_id = ?", (proj_id,))
    cur.execute("DELETE FROM reports WHERE project_id = ?", (proj_id,))
    cur.execute("DELETE FROM evaluations WHERE project_id = ?", (proj_id,))
    cur.execute("DELETE FROM activity WHERE project_id = ?", (proj_id,))
    cur.execute("DELETE FROM projects WHERE id = ?", (proj_id,))
    con.commit(); con.close()
    flash("Project deleted", "success")
    return redirect(url_for('home'))

# ---------- Faculty dashboard (role protected) ----------
@app.route("/faculty/dashboard")
def faculty_dashboard():
    user = current_user()

    if not user or user["role"] != "faculty":
        flash("Access denied", "error")
        return redirect(url_for("home"))

    con = get_db()
    cur = con.cursor()

    # Faculty sees only the projects where they are guide
    cur.execute("SELECT * FROM projects WHERE guide = ?", (user["name"],))
    projects = cur.fetchall()

    # Correct recent activity → join activity + projects
    cur.execute("""
        SELECT a.*, p.title, p.project_id
        FROM activity a
        JOIN projects p ON a.project_id = p.id
        WHERE p.guide = ?
        ORDER BY a.created_on DESC
        LIMIT 10
    """, (user["name"],))
    recent_activity = cur.fetchall()

    con.close()

    return render_template(
        "faculty_dashboard.html",
        user=user,
        projects=projects,
        recent_activity=recent_activity
    )

# ------------------ LEVEL-3: Analytics API ------------------
@app.route("/api/stats")
def api_stats():
    con = get_db(); cur = con.cursor()
    cur.execute("SELECT department, COUNT(*) as cnt FROM projects GROUP BY department")
    by_dept = {row['department'] or 'N/A': row['cnt'] for row in cur.fetchall()}
    cur.execute("SELECT status, COUNT(*) as cnt FROM projects GROUP BY status")
    by_status = {row['status'] or 'Not Started': row['cnt'] for row in cur.fetchall()}
    cur.execute("SELECT id, project_id, title FROM projects")
    projects = cur.fetchall()
    proj_progress = []
    for p in projects:
        cur.execute("SELECT COUNT(*) as total FROM progress WHERE project_id = ?", (p['id'],))
        tot = cur.fetchone()['total'] or 0
        cur.execute("SELECT COUNT(*) as done FROM progress WHERE project_id = ? AND status = 'completed'", (p['id'],))
        done = cur.fetchone()['done'] or 0
        pct = int((done / tot) * 100) if tot else 0
        proj_progress.append({'id': p['id'], 'project_id': p['project_id'], 'title': p['title'], 'percent': pct})
    cur.execute("SELECT guide, COUNT(*) as cnt FROM projects GROUP BY guide")
    guide_counts = {row['guide'] or 'N/A': row['cnt'] for row in cur.fetchall()}
    con.close()
    return jsonify({
        'by_department': by_dept,
        'by_status': by_status,
        'project_progress': proj_progress,
        'by_guide': guide_counts
    })

# ------------------ LEVEL-3: PDF export (WeasyPrint) ------------------
@app.route("/project/<int:proj_id>/export")
def export_project_pdf(proj_id):
    try:
        from weasyprint import HTML
    except Exception:
        flash("WeasyPrint not installed. Run: pip install weasyprint", "error")
        return redirect(url_for("project_detail", proj_id=proj_id))
    con = get_db(); cur = con.cursor()
    cur.execute("SELECT * FROM projects WHERE id = ?", (proj_id,))
    project = cur.fetchone()
    if not project:
        con.close(); flash("Project not found", "error"); return redirect(url_for('home'))
    cur.execute("SELECT * FROM progress WHERE project_id = ? ORDER BY updated_on DESC", (proj_id,))
    progress = cur.fetchall()
    cur.execute("SELECT * FROM reports WHERE project_id = ? ORDER BY submitted_on DESC", (proj_id,))
    reports = cur.fetchall()
    cur.execute("SELECT * FROM evaluations WHERE project_id = ? ORDER BY evaluated_on DESC LIMIT 1", (proj_id,))
    evaluation = cur.fetchone()
    con.close()
    html = render_template("export_project.html", project=project, progress=progress, reports=reports, evaluation=evaluation)
    pdf = HTML(string=html).write_pdf()
    return Response(pdf, mimetype='application/pdf',
                    headers={"Content-Disposition": f"attachment;filename={project['project_id']}_summary.pdf"})

# ------------------ LEVEL-3: Notifications / Activity endpoints (simple) ------------------
@app.route("/api/notifications")
def api_notifications():
    con = get_db(); cur = con.cursor()
    cur.execute("""SELECT a.*, p.project_id AS pid, p.title AS ptitle
                   FROM activity a LEFT JOIN projects p ON a.project_id = p.id
                   ORDER BY created_on DESC LIMIT 10""")
    items = [dict(r) for r in cur.fetchall()]
    con.close()
    return jsonify(items)

# Admin page stub (requires role admin)
@app.route("/admin")
@role_required('admin')
def admin_panel():
    con = get_db(); cur = con.cursor()
    cur.execute("SELECT * FROM users ORDER BY created_at DESC")
    users = cur.fetchall()
    cur.execute("SELECT * FROM projects ORDER BY created_at DESC")
    projects = cur.fetchall()
    con.close()
    return render_template("admin.html", users=users, projects=projects)

@app.route("/student/dashboard")
@role_required('student')
def student_dashboard():
    user = current_user()
    con = get_db()
    cur = con.cursor()

    # Projects the student created
    cur.execute("SELECT * FROM projects WHERE created_by = ?", (user['id'],))
    my_projects = cur.fetchall()
    con.close()

    return render_template("student_dashboard.html", user=user, my_projects=my_projects)

@app.context_processor
def inject_datetime():
    return {'datetime': datetime}

@app.context_processor
def inject_year():
    return {"current_year": datetime.utcnow().year}

def generate_otp():
    return f"{randint(100000, 999999)}"


@app.route("/auth/send-otp", methods=["POST"])
def send_otp():
    name = request.form.get("name")
    email = request.form.get("email").lower()
    password = request.form.get("password")
    role = request.form.get("role")

    if not email:
        flash("Email required", "error")
        return redirect(url_for("register"))

    # Check if email exists
    con = get_db()
    cur = con.cursor()
    cur.execute("SELECT id FROM users WHERE email = ?", (email,))
    exists = cur.fetchone()
    if exists:
        con.close()
        flash("Email already registered", "error")
        return redirect(url_for("register"))
    con.close()

    otp = generate_otp()

    # Save in session
    session["pending_user"] = {
        "name": name,
        "email": email,
        "password": password,
        "role": role,
        "otp": otp
    }

    # Send email
    server = smtplib.SMTP("smtp.gmail.com", 587)
    server.starttls()
    server.login("sp8424468@gmail.com", "kisxfzzaosofodif")
    server.sendmail(
        "YOUR_EMAIL@gmail.com",
        email,
        f"Subject: Project Portal OTP\n\nYour OTP is: {otp}"
    )
    server.quit()

    flash("OTP sent to your email", "success")
    return redirect(url_for("verify_otp"))

@app.route("/auth/verify-otp", methods=["GET", "POST"])
def verify_otp():
    if request.method == "GET":
        return render_template("verify_otp.html")

    entered_otp = request.form.get("code")
    pending = session.get("pending_user")

    if not pending:
        flash("Session expired. Please register again.", "error")
        return redirect(url_for("register"))

    if entered_otp != pending["otp"]:
        flash("Invalid OTP. Try again.", "error")
        return redirect(url_for("verify_otp"))

    # Save user
    con = get_db()
    cur = con.cursor()
    cur.execute("""
        INSERT INTO users (name, email, password_hash, role, is_verified, created_at)
        VALUES (?, ?, ?, ?, 1, ?)
    """, (
        pending["name"],
        pending["email"].lower(),
        generate_password_hash(pending["password"]),
        pending["role"],
        datetime.utcnow().isoformat()
    ))
    con.commit()
    con.close()

    # Clear session
    session.pop("pending_user", None)

    flash("Account created successfully! Login now.", "success")
    return redirect(url_for("login"))

def send_email(to_email, subject, message):
    EMAIL = "sp8424468@gmail.com"
    APP_PASSWORD = "kisxfzzaosofodif"

    try:
        msg = EmailMessage()
        msg['Subject'] = subject
        msg['From'] = EMAIL
        msg['To'] = to_email
        msg.set_content(message)

        server = smtplib.SMTP("smtp.gmail.com", 587)
        server.starttls()
        server.login(EMAIL, APP_PASSWORD)
        server.send_message(msg)
        server.quit()
        return True

    except Exception as e:
        print("Email Error:", e)
        return False


# ---------- Run ----------
if __name__ == "__main__":
    init_db()
    # Use 0.0.0.0 only if you want external access locally
    app.run(debug=True, host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))