-- CampusPass Database Schema (SQLite & PostgreSQL compatible)

CREATE TABLE IF NOT EXISTS profiles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE,
    full_name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('student', 'teacher', 'dept_admin', 'sys_admin')),
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS students (
    profile_id INTEGER PRIMARY KEY REFERENCES profiles(id) ON DELETE CASCADE,
    student_id TEXT NOT NULL UNIQUE,
    department TEXT NOT NULL DEFAULT '',
    semester TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS teachers (
    profile_id INTEGER PRIMARY KEY REFERENCES profiles(id) ON DELETE CASCADE,
    teacher_id TEXT NOT NULL UNIQUE,
    department TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS subjects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    teacher_profile_id INTEGER NOT NULL REFERENCES teachers(profile_id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    code TEXT NOT NULL UNIQUE,
    join_code TEXT NOT NULL UNIQUE,
    join_code_expires_at TEXT,
    join_code_revoked INTEGER NOT NULL DEFAULT 0 CHECK (join_code_revoked IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS enrollments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_profile_id INTEGER NOT NULL REFERENCES students(profile_id) ON DELETE CASCADE,
    subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    enrolled_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (student_profile_id, subject_id)
);

CREATE TABLE IF NOT EXISTS face_profiles (
    student_profile_id INTEGER PRIMARY KEY REFERENCES students(profile_id) ON DELETE CASCADE,
    encrypted_embedding BLOB NOT NULL,
    sample_count INTEGER NOT NULL DEFAULT 1 CHECK (sample_count >= 1),
    consent_given INTEGER NOT NULL CHECK (consent_given = 1),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS voice_profiles (
    student_profile_id INTEGER PRIMARY KEY REFERENCES students(profile_id) ON DELETE CASCADE,
    encrypted_embedding BLOB NOT NULL,
    sample_count INTEGER NOT NULL DEFAULT 1 CHECK (sample_count >= 1),
    consent_given INTEGER NOT NULL CHECK (consent_given = 1),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS voice_challenges (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_profile_id INTEGER NOT NULL REFERENCES students(profile_id) ON DELETE CASCADE,
    session_id INTEGER,
    challenge_code TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used INTEGER NOT NULL DEFAULT 0 CHECK (used IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS devices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_fingerprint TEXT NOT NULL UNIQUE,
    first_seen_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS student_devices (
    student_profile_id INTEGER NOT NULL REFERENCES students(profile_id) ON DELETE CASCADE,
    device_id INTEGER NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
    last_seen_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (student_profile_id, device_id)
);

CREATE TABLE IF NOT EXISTS attendance_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    teacher_profile_id INTEGER NOT NULL REFERENCES teachers(profile_id) ON DELETE CASCADE,
    mode TEXT NOT NULL CHECK (mode IN ('face', 'voice', 'face+voice')),
    totp_secret TEXT NOT NULL,
    teacher_lat REAL NOT NULL,
    teacher_lon REAL NOT NULL,
    radius_meters REAL NOT NULL CHECK (radius_meters > 0),
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'ended')),
    started_at TEXT NOT NULL DEFAULT (datetime('now')),
    expires_at TEXT NOT NULL,
    ended_at TEXT
);

CREATE TABLE IF NOT EXISTS attendance_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES attendance_sessions(id) ON DELETE CASCADE,
    student_profile_id INTEGER NOT NULL REFERENCES students(profile_id) ON DELETE CASCADE,
    teacher_profile_id INTEGER NOT NULL REFERENCES teachers(profile_id) ON DELETE CASCADE,
    subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    marked_date TEXT NOT NULL,
    marked_time TEXT NOT NULL,
    face_result TEXT NOT NULL,
    voice_result TEXT NOT NULL,
    location_result TEXT NOT NULL,
    distance_meters REAL NOT NULL,
    radius_meters REAL NOT NULL,
    risk_score INTEGER NOT NULL DEFAULT 0,
    risk_level TEXT NOT NULL DEFAULT 'LOW',
    risk_reasons TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL CHECK (status IN ('PRESENT', 'REVIEW', 'REJECTED')),
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (session_id, student_profile_id)
);

CREATE TABLE IF NOT EXISTS location_updates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES attendance_sessions(id) ON DELETE CASCADE,
    student_profile_id INTEGER NOT NULL REFERENCES students(profile_id) ON DELETE CASCADE,
    latitude REAL NOT NULL,
    longitude REAL NOT NULL,
    accuracy_meters REAL NOT NULL,
    distance_meters REAL NOT NULL,
    inside_geofence INTEGER NOT NULL CHECK (inside_geofence IN (0, 1)),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS review_actions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    attendance_record_id INTEGER NOT NULL REFERENCES attendance_records(id) ON DELETE CASCADE,
    teacher_profile_id INTEGER NOT NULL REFERENCES teachers(profile_id) ON DELETE CASCADE,
    decision TEXT NOT NULL CHECK (decision IN ('APPROVED', 'REJECTED')),
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_profile_id INTEGER REFERENCES profiles(id) ON DELETE SET NULL,
    action TEXT NOT NULL,
    details TEXT NOT NULL,
    prev_hash TEXT NOT NULL,
    entry_hash TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_enrollments_student ON enrollments(student_profile_id);
CREATE INDEX IF NOT EXISTS idx_enrollments_subject ON enrollments(subject_id);
CREATE INDEX IF NOT EXISTS idx_sessions_subject ON attendance_sessions(subject_id);
CREATE INDEX IF NOT EXISTS idx_records_session ON attendance_records(session_id);
CREATE INDEX IF NOT EXISTS idx_records_student ON attendance_records(student_profile_id);
CREATE INDEX IF NOT EXISTS idx_locations_session ON location_updates(session_id);
