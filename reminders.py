"""Generate daily occurrences from stored alarms and process unconfirmed doses.
All timestamps use the computer running Flask's local clock.
"""
from datetime import datetime, date, timedelta
from email.message import EmailMessage
import os
import smtplib
import ssl
from apscheduler.schedulers.background import BackgroundScheduler
from database import connect

def stamp(value):
    return value.strftime("%Y-%m-%dT%H:%M:%S")

def sync_doses(db, now=None):
    now = now or datetime.now()
    today = now.date()
    # Generate all occurrences through tomorrow (including downtime), without duplicates.
    rows = db.execute("""SELECT a.id AS alarm_id,a.time,a.effective_from,m.* FROM alarms a
                         JOIN medicines m ON a.medicine_id=m.id
                         WHERE a.enabled=1 AND a.deleted=0 AND m.active=1 AND m.start_date<=? AND m.end_date>=m.start_date""",
                      ((today + timedelta(days=1)).isoformat(),)).fetchall()
    for row in rows:
        first = max(date.fromisoformat(row["start_date"]),date.fromisoformat(row["effective_from"][:10]))
        last = min(date.fromisoformat(row["end_date"]), today + timedelta(days=1))
        day = first
        while day <= last:
            due = datetime.fromisoformat(day.isoformat() + "T" + row["time"])
            if stamp(due) >= max(row["created_at"],row["effective_from"]):
                db.execute("""INSERT OR IGNORE INTO doses(medicine_id,alarm_id,scheduled_at,name,dosage,food)
                              VALUES(?,?,?,?,?,?)""",
                           (row["id"],row["alarm_id"],stamp(due),row["name"],row["dosage"],row["food"]))
            day += timedelta(days=1)
    # Pending isn't evidence of not swallowing; track Unconfirmed separately.
    db.execute("""UPDATE doses SET status='Unconfirmed'
                  WHERE status IN ('Pending','Snoozed') AND id IN (
                  SELECT d.id FROM doses d JOIN medicines m ON m.id=d.medicine_id
                  JOIN users u ON u.id=m.user_id
                  WHERE datetime(COALESCE(d.snoozed_until,d.scheduled_at),'+'||u.grace_minutes||' minutes')
                  <=datetime(?))""", (stamp(now),))
    db.commit()

def process_email(db):
    sender = os.getenv("SMARTDOSE_EMAIL")
    password = os.getenv("SMARTDOSE_PASSWORD")
    if not sender or not password:
        return
    users = db.execute("SELECT * FROM users WHERE caregiver_consent=1 AND caregiver_email<>''").fetchall()
    for user in users:
        rows = db.execute("""SELECT d.id FROM doses d JOIN medicines m ON d.medicine_id=m.id
                             WHERE m.user_id=? AND d.status IN ('Missed','Unconfirmed')
                             AND d.notified=0 ORDER BY d.scheduled_at""", (user["id"],)).fetchall()
        if len(rows) < user["alert_after"]:
            continue
        msg = EmailMessage()
        msg["From"] = sender
        msg["To"] = user["caregiver_email"]
        msg["Subject"] = "SmartDose AI — reminder follow-up"
        msg.set_content("The patient has " + str(len(rows)) + " missed or unconfirmed scheduled dose(s). "
                        "Please check with the patient. An unconfirmed dose is not proof of a missed dose. "
                        "Contact a qualified professional for medication questions.")
        try:
            with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=12, context=ssl.create_default_context()) as smtp:
                smtp.login(sender,password)
                smtp.send_message(msg)
            for row in rows:
                db.execute("UPDATE doses SET notified=1 WHERE id=?", (row["id"],))
                db.execute("INSERT INTO notifications(user_id,dose_id,sent_at,status) VALUES(?,?,?,?)",
                           (user["id"],row["id"],stamp(datetime.now()),"Sent"))
            db.commit()
        except (OSError,smtplib.SMTPException,ValueError):
            # Leave the records unsent. Avoid logging patient details or credentials.
            print("Caregiver email delivery failed; check SMTP settings.")

def start_worker(app):
    def worker():
        try:
            with app.app_context(), connect() as db:
                sync_doses(db)
                process_email(db)
        except Exception as error:
            print("Reminder worker:", type(error).__name__)
    scheduler = BackgroundScheduler(daemon=True)
    scheduler.add_job(worker, "interval", seconds=30, max_instances=1,
                      coalesce=True, next_run_time=datetime.now())
    scheduler.start()
    return scheduler
