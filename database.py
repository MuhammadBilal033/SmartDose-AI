"""SQLite storage with per-patient ownership checks in routes."""
import sqlite3
from flask import current_app, g

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
 id INTEGER PRIMARY KEY, name TEXT NOT NULL, age INTEGER NOT NULL,
 email TEXT UNIQUE NOT NULL, password TEXT NOT NULL,
 voice TEXT NOT NULL DEFAULT 'female', voice_name TEXT NOT NULL DEFAULT '',
 ringtone TEXT NOT NULL DEFAULT 'gentle', theme TEXT NOT NULL DEFAULT 'light',
 caregiver_name TEXT NOT NULL DEFAULT '', caregiver_email TEXT NOT NULL DEFAULT '',
 caregiver_consent INTEGER NOT NULL DEFAULT 0, alert_after INTEGER NOT NULL DEFAULT 2,
 grace_minutes INTEGER NOT NULL DEFAULT 15
);
CREATE TABLE IF NOT EXISTS medicines (
 id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
 name TEXT NOT NULL, dosage TEXT NOT NULL, frequency INTEGER NOT NULL,
 food TEXT NOT NULL, start_date TEXT NOT NULL, end_date TEXT NOT NULL,
 active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS alarms (
 id INTEGER PRIMARY KEY, medicine_id INTEGER NOT NULL REFERENCES medicines(id),
 time TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1,
 effective_from TEXT NOT NULL, deleted INTEGER NOT NULL DEFAULT 0,
 UNIQUE(medicine_id,time)
);
CREATE TABLE IF NOT EXISTS doses (
 id INTEGER PRIMARY KEY, medicine_id INTEGER NOT NULL REFERENCES medicines(id),
 alarm_id INTEGER NOT NULL REFERENCES alarms(id), scheduled_at TEXT NOT NULL,
 name TEXT NOT NULL, dosage TEXT NOT NULL, food TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'Pending', snoozed_until TEXT,
 snoozes INTEGER NOT NULL DEFAULT 0, responded_at TEXT, notified INTEGER NOT NULL DEFAULT 0,
 UNIQUE(alarm_id,scheduled_at)
);
CREATE TABLE IF NOT EXISTS notifications (
 id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
 dose_id INTEGER NOT NULL REFERENCES doses(id), sent_at TEXT NOT NULL, status TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS dose_time ON doses(scheduled_at,status);
"""

def connect():
    db = sqlite3.connect(current_app.config["DATABASE"], timeout=15)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db

def get_db():
    if "db" not in g:
        g.db = connect()
    return g.db

def close_db(error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()

def init_db():
    with connect() as db:
        db.executescript(SCHEMA)
