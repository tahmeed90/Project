"""
Face Recognition Attendance System
-----------------------------------
Flask backend. Uses the `face_recognition` (dlib) library to enroll
students and recognize them from webcam frames sent by the browser.

Run:
    pip install -r requirements.txt
    python app.py

Then open http://127.0.0.1:5000
"""

import base64
import glob
import io
import json
import os
import pickle
import sqlite3
from datetime import datetime, date

import numpy as np
from flask import Flask, request, jsonify, render_template, g
from PIL import Image

try:
    import face_recognition
    FACE_LIB_AVAILABLE = True
except ImportError:
    # Lets the app still boot (e.g. for UI preview) even if dlib isn't
    # installed yet. Registration/recognition routes will return a clear
    # error until the dependency is installed.
    FACE_LIB_AVAILABLE = False

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "attendance.db")
ENCODINGS_PATH = os.path.join(BASE_DIR, "encodings.pickle")
FACES_DIR = os.path.join(BASE_DIR, "known_faces")
SETTINGS_PATH = os.path.join(BASE_DIR, "settings.json")

os.makedirs(FACES_DIR, exist_ok=True)

app = Flask(__name__)

# ---------------------------------------------------------------------------
# Settings (cutoff time for "late" status)
# ---------------------------------------------------------------------------

DEFAULT_SETTINGS = {"cutoff_time": "09:00", "match_tolerance": 0.5}


def load_settings():
    if os.path.exists(SETTINGS_PATH):
        with open(SETTINGS_PATH, "r") as f:
            data = json.load(f)
            merged = DEFAULT_SETTINGS.copy()
            merged.update(data)
            return merged
    return DEFAULT_SETTINGS.copy()


def save_settings(settings):
    with open(SETTINGS_PATH, "w") as f:
        json.dump(settings, f)


# ---------------------------------------------------------------------------
# Database helpers
# ---------------------------------------------------------------------------

def get_db():
    db = getattr(g, "_database", None)
    if db is None:
        db = g._database = sqlite3.connect(DB_PATH)
        db.row_factory = sqlite3.Row
    return db


@app.teardown_appcontext
def close_connection(exception):
    db = getattr(g, "_database", None)
    if db is not None:
        db.close()


def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS students (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            roll_no TEXT,
            registered_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS attendance (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            date TEXT NOT NULL,
            time_in TEXT NOT NULL,
            status TEXT NOT NULL,
            FOREIGN KEY(student_id) REFERENCES students(id)
        )
        """
    )
    conn.commit()
    conn.close()


# ---------------------------------------------------------------------------
# Encodings store (name -> list of 128-d face encodings)
# ---------------------------------------------------------------------------

def load_encodings():
    if os.path.exists(ENCODINGS_PATH):
        with open(ENCODINGS_PATH, "rb") as f:
            return pickle.load(f)
    return {}


def save_encodings(data):
    with open(ENCODINGS_PATH, "wb") as f:
        pickle.dump(data, f)


def decode_image(data_url):
    """Convert a base64 data URL (from <canvas>.toDataURL()) to an RGB numpy array."""
    if "," in data_url:
        data_url = data_url.split(",", 1)[1]
    img_bytes = base64.b64decode(data_url)
    img = Image.open(io.BytesIO(img_bytes)).convert("RGB")
    return np.array(img)


# ---------------------------------------------------------------------------
# Page routes
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    conn = get_db()
    today = date.today().isoformat()
    total_students = conn.execute("SELECT COUNT(*) c FROM students").fetchone()["c"]
    present_today = conn.execute(
        "SELECT COUNT(*) c FROM attendance WHERE date = ?", (today,)
    ).fetchone()["c"]
    late_today = conn.execute(
        "SELECT COUNT(*) c FROM attendance WHERE date = ? AND status = 'Late'",
        (today,),
    ).fetchone()["c"]
    recent = conn.execute(
        "SELECT name, time_in, status FROM attendance WHERE date = ? ORDER BY id DESC LIMIT 8",
        (today,),
    ).fetchall()
    return render_template(
        "index.html",
        total_students=total_students,
        present_today=present_today,
        late_today=late_today,
        on_time_today=present_today - late_today,
        recent=recent,
        face_lib_available=FACE_LIB_AVAILABLE,
    )


@app.route("/register")
def register_page():
    return render_template("register.html", face_lib_available=FACE_LIB_AVAILABLE)


@app.route("/attendance")
def attendance_page():
    settings = load_settings()
    return render_template(
        "attendance.html", settings=settings, face_lib_available=FACE_LIB_AVAILABLE
    )


# ---------------------------------------------------------------------------
# API: registration
# ---------------------------------------------------------------------------

@app.route("/api/register", methods=["POST"])
def api_register():
    if not FACE_LIB_AVAILABLE:
        return jsonify(ok=False, message="face_recognition is not installed on the server."), 500

    payload = request.get_json(force=True)
    name = (payload.get("name") or "").strip()
    roll_no = (payload.get("roll_no") or "").strip()
    image_data = payload.get("image")

    if not name:
        return jsonify(ok=False, message="Please enter a name."), 400
    if not image_data:
        return jsonify(ok=False, message="No image captured."), 400

    try:
        frame = decode_image(image_data)
    except Exception:
        return jsonify(ok=False, message="Could not read the captured image."), 400

    face_locations = face_recognition.face_locations(frame)
    if len(face_locations) == 0:
        return jsonify(ok=False, message="No face detected. Face the camera directly and try again."), 422
    if len(face_locations) > 1:
        return jsonify(ok=False, message="Multiple faces detected. Only one person should be in frame."), 422

    encodings = face_recognition.face_encodings(frame, known_face_locations=face_locations)
    encoding = encodings[0]

    conn = get_db()
    cur = conn.execute(
        "INSERT INTO students (name, roll_no, registered_at) VALUES (?, ?, ?)",
        (name, roll_no, datetime.now().isoformat(timespec="seconds")),
    )
    conn.commit()
    student_id = cur.lastrowid

    store = load_encodings()
    store.setdefault(name, []).append(encoding)
    save_encodings(store)

    # Save a reference snapshot
    safe_name = "".join(c for c in name if c.isalnum() or c in (" ", "_", "-")).strip()
    img = Image.fromarray(frame)
    img.save(os.path.join(FACES_DIR, f"{student_id}_{safe_name}.jpg"))

    return jsonify(ok=True, message=f"{name} registered successfully.", student_id=student_id)


# ---------------------------------------------------------------------------
# API: recognition / attendance marking
# ---------------------------------------------------------------------------

@app.route("/api/recognize", methods=["POST"])
def api_recognize():
    if not FACE_LIB_AVAILABLE:
        return jsonify(ok=False, message="face_recognition is not installed on the server."), 500

    payload = request.get_json(force=True)
    image_data = payload.get("image")
    if not image_data:
        return jsonify(ok=False, message="No image captured."), 400

    settings = load_settings()
    tolerance = float(settings.get("match_tolerance", 0.5))
    cutoff_str = settings.get("cutoff_time", "09:00")

    try:
        frame = decode_image(image_data)
    except Exception:
        return jsonify(ok=False, message="Could not read the captured image."), 400

    store = load_encodings()
    if not store:
        return jsonify(ok=True, results=[], message="No registered students yet."), 200

    all_names = []
    all_encodings = []
    for name, enc_list in store.items():
        for enc in enc_list:
            all_names.append(name)
            all_encodings.append(enc)

    face_locations = face_recognition.face_locations(frame)
    face_encodings = face_recognition.face_encodings(frame, known_face_locations=face_locations)

    results = []
    conn = get_db()
    today = date.today().isoformat()
    now = datetime.now()
    cutoff_hh, cutoff_mm = [int(x) for x in cutoff_str.split(":")]
    cutoff_dt = now.replace(hour=cutoff_hh, minute=cutoff_mm, second=0, microsecond=0)

    for face_encoding, location in zip(face_encodings, face_locations):
        distances = face_recognition.face_distance(all_encodings, face_encoding)
        if len(distances) == 0:
            results.append({"name": "Unknown", "status": None, "message": "Not recognized"})
            continue

        best_idx = int(np.argmin(distances))
        best_distance = float(distances[best_idx])

        if best_distance > tolerance:
            results.append({"name": "Unknown", "status": None, "message": "Not recognized"})
            continue

        name = all_names[best_idx]
        student = conn.execute(
            "SELECT id FROM students WHERE name = ? ORDER BY id LIMIT 1", (name,)
        ).fetchone()
        if student is None:
            results.append({"name": name, "status": None, "message": "No student record found"})
            continue
        student_id = student["id"]

        already = conn.execute(
            "SELECT id, time_in, status FROM attendance WHERE student_id = ? AND date = ?",
            (student_id, today),
        ).fetchone()

        if already:
            results.append(
                {
                    "name": name,
                    "status": already["status"],
                    "time_in": already["time_in"],
                    "message": "Already marked today",
                    "already_marked": True,
                    "confidence": round((1 - best_distance) * 100, 1),
                }
            )
            continue

        status = "Late" if now > cutoff_dt else "On Time"
        time_in = now.strftime("%H:%M:%S")
        conn.execute(
            "INSERT INTO attendance (student_id, name, date, time_in, status) VALUES (?, ?, ?, ?, ?)",
            (student_id, name, today, time_in, status),
        )
        conn.commit()

        results.append(
            {
                "name": name,
                "status": status,
                "time_in": time_in,
                "message": "Attendance marked",
                "already_marked": False,
                "confidence": round((1 - best_distance) * 100, 1),
            }
        )

    return jsonify(ok=True, results=results)


# ---------------------------------------------------------------------------
# API: data for tables / dashboard
# ---------------------------------------------------------------------------

@app.route("/api/attendance/today")
def api_attendance_today():
    conn = get_db()
    today = date.today().isoformat()
    rows = conn.execute(
        "SELECT name, time_in, status FROM attendance WHERE date = ? ORDER BY time_in DESC",
        (today,),
    ).fetchall()
    return jsonify(
        ok=True,
        date=today,
        records=[dict(r) for r in rows],
    )


@app.route("/api/students")
def api_students():
    conn = get_db()
    rows = conn.execute(
        "SELECT id, name, roll_no, registered_at FROM students ORDER BY id DESC"
    ).fetchall()
    return jsonify(ok=True, students=[dict(r) for r in rows])


@app.route("/api/students/<int:student_id>", methods=["DELETE"])
def api_delete_student(student_id):
    conn = get_db()
    student = conn.execute(
        "SELECT id, name FROM students WHERE id = ?",
        (student_id,),
    ).fetchone()
    if student is None:
        return jsonify(ok=False, message="Student not found."), 404

    student_name = student["name"]

    conn.execute("DELETE FROM attendance WHERE student_id = ?", (student_id,))
    conn.execute("DELETE FROM students WHERE id = ?", (student_id,))
    conn.commit()

    store = load_encodings()
    if student_name in store:
        enc_list = store[student_name]
        if enc_list:
            enc_list.pop()
            if not enc_list:
                del store[student_name]
            save_encodings(store)

    for photo_path in glob.glob(os.path.join(FACES_DIR, f"{student_id}_*")):
        try:
            os.remove(photo_path)
        except OSError:
            pass

    return jsonify(ok=True, message=f"{student_name} removed successfully.")


@app.route("/api/settings", methods=["GET", "POST"])
def api_settings():
    if request.method == "GET":
        return jsonify(ok=True, settings=load_settings())

    payload = request.get_json(force=True)
    settings = load_settings()
    if "cutoff_time" in payload:
        settings["cutoff_time"] = payload["cutoff_time"]
    if "match_tolerance" in payload:
        settings["match_tolerance"] = float(payload["match_tolerance"])
    save_settings(settings)
    return jsonify(ok=True, settings=settings)


if __name__ == "__main__":
    init_db()
    app.run(debug=True, host="0.0.0.0", port=5000)
else:
    init_db()
