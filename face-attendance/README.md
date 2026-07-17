# Sentinel — Face Recognition Attendance System

Flask + `face_recognition` (dlib) web app: register students by face, then
scan a live webcam feed to mark attendance automatically, flagging students
as **On Time** or **Late** against a configurable cutoff.

## Setup

```bash
cd face-attendance
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate

pip install -r requirements.txt
```

`face_recognition` depends on **dlib**, which needs CMake + a C++ compiler to
build from source. There are two ways to get it installed:

**Option A — Python 3.10–3.12, or you already have a build toolchain:**

```bash
pip install dlib face_recognition
```

- Windows: install "Visual Studio Build Tools" (Desktop C++ workload) + CMake
  first if the build fails.
- Mac: `brew install cmake`
- Linux: `sudo apt-get install cmake build-essential`

**Option B — Python 3.13/3.14, or Option A's build fails (tested and confirmed working):**

```bash
pip install "setuptools<81"
pip install dlib-bin
pip install face_recognition_models
pip install --no-deps face_recognition
```

Why each line is needed:
- `dlib-bin` is a precompiled dlib binary on PyPI with wheels for Python
  3.10–3.14 on Windows/Mac/Linux — no compiler needed. It installs as the
  same `dlib` import, so `face_recognition` can't tell the difference.
- `setuptools<81` — `face_recognition_models` still imports `pkg_resources`,
  which newer `setuptools` versions (81+) removed. Pinning avoids that
  `ModuleNotFoundError`.
- `--no-deps` on the last line — without it, pip tries to install the real
  `dlib` package from PyPI (which has no prebuilt wheel and fails to build
  on newer Python). `--no-deps` skips that and reuses the `dlib-bin` you
  already installed.

Either way, finish with:

```bash
pip install -r requirements.txt
```

## Run

```bash
python app.py
```

Open **http://127.0.0.1:5000**. Your browser will ask for camera permission —
allow it (works over `localhost`; for a phone/other device you'll need HTTPS
or a tunnel like ngrok, since browsers require a secure context for camera
access on non-localhost hosts).

## How it works

- **Register student** (`/register`) — capture one face photo per student,
  computes a 128-d face encoding with `face_recognition`, stores it in
  `encodings.pickle`, and saves the student in `attendance.db` (SQLite).
- **Take attendance** (`/attendance`) — streams webcam frames every 2.5s (or
  on demand) to `/api/recognize`. Each recognized face is matched against all
  stored encodings; on a match:
  - If attendance for that student isn't already logged today, it's inserted
    with the current time and a status of **On Time** or **Late**, based on
    the cutoff time you set on that page (saved via `/api/settings`).
  - If already logged today, the scan reports "Already marked" instead of
    duplicating the row.
- **Dashboard** (`/`) — shows total registered students, present/on-time/late
  counts for today, and the most recent check-ins.

## Notes / things you may want to adjust

- Recognition match strictness is controlled by `match_tolerance` in
  `settings.json` (lower = stricter). Default is `0.5`, the standard
  `face_recognition` threshold.
- A student can be re-registered (captured again) to add another face angle
  under the same name — `encodings.pickle` stores a *list* of encodings per
  name, and a match against any of them counts.
- Data lives in `attendance.db` (SQLite), `encodings.pickle`, and
  `known_faces/` (reference snapshots) — all created automatically on first
  run, all git-ignorable if you push this to a repo.
