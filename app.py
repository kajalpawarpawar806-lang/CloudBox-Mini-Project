import os
import sqlite3
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, session, flash, send_from_directory
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "change-this-secret-key")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_FOLDER = os.path.join(BASE_DIR, "uploads")
DB_PATH = os.path.join(BASE_DIR, "database", "database.db")
ALLOWED_EXTENSIONS = {"pdf", "png", "jpg", "jpeg", "txt", "doc", "docx", "zip", "csv", "xlsx"}

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    conn.execute("""CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL
    )""")
    conn.execute("""CREATE TABLE IF NOT EXISTS files (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        filename TEXT NOT NULL,
        size INTEGER NOT NULL,
        uploaded_at TEXT NOT NULL,
        FOREIGN KEY(user_id) REFERENCES users(id)
    )""")
    conn.commit()
    conn.close()


def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


@app.route("/")
def index():
    if "user_id" in session:
        return redirect(url_for("dashboard"))
    return redirect(url_for("login"))


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form["username"].strip()
        password = request.form["password"]
        if not username or not password:
            flash("Username and password are required.")
            return redirect(url_for("register"))
        conn = get_db()
        try:
            conn.execute("INSERT INTO users (username, password) VALUES (?, ?)", (username, password))
            conn.commit()
            flash("Registration successful. Please login.")
            return redirect(url_for("login"))
        except sqlite3.IntegrityError:
            flash("Username already exists.")
        finally:
            conn.close()
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form["username"].strip()
        password = request.form["password"]
        conn = get_db()
        user = conn.execute("SELECT * FROM users WHERE username=? AND password=?", (username, password)).fetchone()
        conn.close()
        if user:
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            return redirect(url_for("dashboard"))
        flash("Invalid username or password.")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/dashboard")
def dashboard():
    if "user_id" not in session:
        return redirect(url_for("login"))
    conn = get_db()
    files = conn.execute("SELECT * FROM files WHERE user_id=? ORDER BY id DESC", (session["user_id"],)).fetchall()
    conn.close()
    return render_template("dashboard.html", files=files)


@app.route("/upload", methods=["POST"])
def upload():
    if "user_id" not in session:
        return redirect(url_for("login"))
    file = request.files.get("file")
    if not file or file.filename == "":
        flash("Please select a file.")
        return redirect(url_for("dashboard"))
    if not allowed_file(file.filename):
        flash("File type is not allowed.")
        return redirect(url_for("dashboard"))

    filename = secure_filename(file.filename)
    stored_name = f"{session['user_id']}_{datetime.now().strftime('%Y%m%d%H%M%S%f')}_{filename}"
    path = os.path.join(app.config["UPLOAD_FOLDER"], stored_name)
    file.save(path)
    size = os.path.getsize(path)

    conn = get_db()
    conn.execute(
        "INSERT INTO files (user_id, filename, size, uploaded_at) VALUES (?, ?, ?, ?)",
        (session["user_id"], filename, size, datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    )
    conn.commit()
    conn.close()
    flash("File uploaded successfully.")
    return redirect(url_for("dashboard"))


@app.route("/download/<int:file_id>")
def download(file_id):
    if "user_id" not in session:
        return redirect(url_for("login"))
    conn = get_db()
    row = conn.execute("SELECT * FROM files WHERE id=? AND user_id=?", (file_id, session["user_id"])).fetchone()
    conn.close()
    if not row:
        return "File not found", 404
    prefix = f"{session['user_id']}_"
    candidates = [f for f in os.listdir(UPLOAD_FOLDER) if f.startswith(prefix) and f.endswith("_" + row["filename"])]
    if not candidates:
        return "Stored file not found", 404
    return send_from_directory(UPLOAD_FOLDER, candidates[0], as_attachment=True, download_name=row["filename"])


@app.route("/delete/<int:file_id>", methods=["POST"])
def delete(file_id):
    if "user_id" not in session:
        return redirect(url_for("login"))
    conn = get_db()
    row = conn.execute("SELECT * FROM files WHERE id=? AND user_id=?", (file_id, session["user_id"])).fetchone()
    if row:
        prefix = f"{session['user_id']}_"
        for name in os.listdir(UPLOAD_FOLDER):
            if name.startswith(prefix) and name.endswith("_" + row["filename"]):
                os.remove(os.path.join(UPLOAD_FOLDER, name))
                break
        conn.execute("DELETE FROM files WHERE id=? AND user_id=?", (file_id, session["user_id"]))
        conn.commit()
        flash("File deleted.")
    conn.close()
    return redirect(url_for("dashboard"))


@app.errorhandler(413)
def too_large(_):
    flash("File is too large. Maximum size is 16 MB.")
    return redirect(url_for("dashboard"))


if __name__ == "__main__":
    init_db()
    app.run(debug=True)
