"""SmartDose AI — Flask app, following the Week 12 train/save/load pattern."""
from pathlib import Path
from datetime import date, datetime, timedelta, time
from functools import wraps
import os, re, secrets, hmac, sqlite3
from flask import (Flask, render_template, request, redirect, url_for, session,
                   flash, g, jsonify, abort)
from werkzeug.security import generate_password_hash, check_password_hash
from database import get_db, close_db, init_db
from reminders import stamp, sync_doses, start_worker
from predict import predict_risk
from ocr import scan_prescription, find_tesseract

BASE = Path(__file__).resolve().parent
FOOD = ("As prescribed", "Before food", "After food", "With food")
RINGTONES = ("gentle", "chime", "bright")

def create_app(config=None):
    app = Flask(__name__, instance_path=str(BASE / "instance"))
    Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    secret_path = Path(app.instance_path) / ".secret"
    if not secret_path.exists():
        secret_path.write_text(secrets.token_hex(32))
    app.config.update(SECRET_KEY=os.getenv("SMARTDOSE_SECRET") or secret_path.read_text(),
                      DATABASE=str(Path(app.instance_path)/"smartdose.db"),
                      MAX_CONTENT_LENGTH=6*1024*1024, SESSION_COOKIE_HTTPONLY=True,
                      SESSION_COOKIE_SAMESITE="Lax", PERMANENT_SESSION_LIFETIME=timedelta(hours=12))
    if config:
        app.config.update(config)

    app.teardown_appcontext(close_db)
    with app.app_context():
        init_db()

    def csrf_token():
        if "csrf" not in session:
            session["csrf"] = secrets.token_hex(24)
        return session["csrf"]

    @app.context_processor
    def context():
        return dict(csrf_token=csrf_token, patient=g.get("patient"),
                    today=date.today().isoformat(), now=datetime.now(),
                    smtp_ready=bool(os.getenv("SMARTDOSE_EMAIL") and os.getenv("SMARTDOSE_PASSWORD")))

    @app.before_request
    def setup():
        if request.method == "POST":
            supplied = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token","")
            expected = session.get("csrf","")
            if not expected or not hmac.compare_digest(supplied,expected):
                abort(400, "Expired form. Refresh the page and try again.")
            if request.endpoint not in ("login","register") and not session.get("user_id"):
                abort(401)
        g.patient = None
        if session.get("user_id"):
            g.patient = get_db().execute("SELECT * FROM users WHERE id=?", (session["user_id"],)).fetchone()
            if g.patient is None:
                session.clear()

    @app.after_request
    def secure(response):
        if request.endpoint != "static":
            response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        return response

    def login_required(func):
        @wraps(func)
        def wrapped(*args, **kwargs):
            if g.patient is None:
                if request.path.startswith("/api/"):
                    return jsonify(error="Sign in again"),401
                return redirect(url_for("login"))
            return func(*args, **kwargs)
        return wrapped

    def value(key, limit=100):
        result = request.form.get(key,"").strip()
        if len(result) > limit:
            raise ValueError("A field is too long.")
        return result

    def integer(key, lower, upper):
        try:
            number = int(request.form.get(key,""))
        except (ValueError, TypeError):
            raise ValueError("Enter valid whole numbers.")
        if not lower <= number <= upper:
            raise ValueError(f"Enter a number from {lower} to {upper}.")
        return number

    def email_ok(address):
        return len(address) <= 150 and bool(re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",address))

    def medicine(mid):
        row = get_db().execute("SELECT * FROM medicines WHERE id=? AND user_id=?",
                               (mid,g.patient["id"])).fetchone()
        if row is None:
            abort(404)
        return row

    def mine_dose(did):
        row = get_db().execute("""SELECT d.* FROM doses d JOIN medicines m ON m.id=d.medicine_id
                                  WHERE d.id=? AND m.user_id=?""",(did,g.patient["id"])).fetchone()
        if row is None:
            abort(404)
        return row

    @app.get("/")
    def home():
        return redirect(url_for("dashboard" if g.patient else "login"))

    @app.route("/login", methods=["GET","POST"])
    def login():
        if g.patient:
            return redirect(url_for("dashboard"))
        if request.method == "POST":
            try:
                user = get_db().execute("SELECT * FROM users WHERE email=?",(value("email",150).lower(),)).fetchone()
                if user and check_password_hash(user["password"],value("password",128)):
                    session.clear()
                    session["user_id"] = user["id"]
                    session.permanent = True
                    return redirect(url_for("dashboard"))
            except ValueError:
                pass
            flash("Email or password is incorrect.","error")
        return render_template("auth.html",mode="login")

    @app.route("/register",methods=["GET","POST"])
    def register():
        if g.patient:
            return redirect(url_for("dashboard"))
        if request.method == "POST":
            try:
                name = value("name",80)
                age = integer("age",1,120)
                email = value("email",150).lower()
                password = value("password",128)
                if not name or not email_ok(email) or len(password)<8:
                    raise ValueError("Enter your name, valid email, and a password with at least 8 characters.")
                db = get_db()
                cursor = db.execute("INSERT INTO users(name,age,email,password) VALUES(?,?,?,?)",
                                    (name,age,email,generate_password_hash(password)))
                db.commit()
                session.clear()
                session["user_id"] = cursor.lastrowid
                session.permanent = True
                return redirect(url_for("dashboard"))
            except sqlite3.IntegrityError:
                flash("That email is already registered. Please sign in.","error")
            except ValueError as error:
                flash(str(error),"error")
        return render_template("auth.html",mode="register")

    @app.post("/logout")
    @login_required
    def logout():
        session.clear()
        return redirect(url_for("login"))

    @app.get("/dashboard")
    @login_required
    def dashboard():
        db = get_db()
        sync_doses(db)
        uid = g.patient["id"]
        meds = db.execute("SELECT * FROM medicines WHERE user_id=? AND active=1 AND end_date>=? ORDER BY id DESC",
                          (uid,date.today().isoformat())).fetchall()
        rows = db.execute("""SELECT d.* FROM doses d JOIN medicines m ON d.medicine_id=m.id
                             WHERE m.user_id=? AND date(d.scheduled_at)=? ORDER BY d.scheduled_at""",
                          (uid,date.today().isoformat())).fetchall()
        stats = dict(total=len(meds), upcoming=sum(r["status"] in ("Pending","Snoozed") for r in rows),
                     taken=sum(r["status"]=="Taken" for r in rows),
                     missed=sum(r["status"] in ("Missed","Unconfirmed") for r in rows))
        return render_template("dashboard.html",medicines=meds,doses=rows,stats=stats)

    @app.route("/medicine/new",methods=["GET","POST"])
    @login_required
    def add_medicine():
        form = {}
        if request.method == "POST":
            form = request.form
            try:
                name, dosage = value("name",120), value("dosage",120)
                frequency = integer("frequency",1,6)
                food = value("food",30)
                start = date.fromisoformat(value("start_date",10))
                duration = integer("duration",1,365)
                if not name or not dosage or not request.form.get("verified") or food not in FOOD:
                    raise ValueError("Verify all prescription details before continuing.")
                if start < date.today() or start > date.today()+timedelta(days=365):
                    raise ValueError("Choose today or a start date within the next year.")
                session["draft"] = dict(name=name,dosage=dosage,frequency=frequency,food=food,
                                        start_date=start.isoformat(),
                                        end_date=(start+timedelta(days=duration-1)).isoformat())
                return redirect(url_for("schedule"))
            except (ValueError, OverflowError) as e:
                flash(str(e) or "Enter valid medicine details.","error")
        return render_template("medicine.html",form=form,food_choices=FOOD,ocr_text="")

    @app.route("/prescription",methods=["GET","POST"])
    @login_required
    def prescription():
        if request.method == "POST":
            upload = request.files.get("prescription")
            if upload and upload.filename:
                try:
                    text, name, dosage = scan_prescription(upload.stream)
                    if not text:
                        flash("No text recognized. Enter the prescription manually.","error")
                    return render_template("medicine.html",form={"name":name,"dosage":dosage},
                                           food_choices=FOOD,ocr_text=text,scanned=True)
                except Exception as error:
                    flash(str(error) if isinstance(error,ValueError) else
                          "Scan failed. Try a clear printed image or enter manually.","error")
            else:
                flash("Select a prescription image first.","error")
        return render_template("prescription.html",ocr_ready=bool(find_tesseract()))

    @app.route("/schedule",methods=["GET","POST"])
    @login_required
    def schedule():
        draft = session.get("draft")
        if not draft:
            return redirect(url_for("add_medicine"))
        if request.method == "POST":
            try:
                times = request.form.getlist("alarm_time")
                if len(times)!=draft["frequency"] or len(set(times))!=len(times):
                    raise ValueError("Choose exactly one distinct time for each prescribed dose.")
                for t in times:
                    if not re.fullmatch(r"\d{2}:\d{2}",t):
                        raise ValueError("Choose a valid time for each alarm.")
                    time.fromisoformat(t)
                if not request.form.get("verified"):
                    raise ValueError("Confirm the schedule matches your prescription.")
                if draft["start_date"] < date.today().isoformat():
                    raise ValueError("The start date has passed; start a new medicine entry.")
                db = get_db()
                current = datetime.now()
                if draft["start_date"] == date.today().isoformat() and not any(t > current.strftime("%H:%M") for t in times) and draft["end_date"] == draft["start_date"]:
                    raise ValueError("Select at least one future alarm for a one-day schedule.")
                cursor = db.execute("""INSERT INTO medicines(user_id,name,dosage,frequency,food,start_date,end_date,created_at)
                                        VALUES(?,?,?,?,?,?,?,?)""",
                                    (g.patient["id"],draft["name"],draft["dosage"],draft["frequency"],draft["food"],
                                     draft["start_date"],draft["end_date"],stamp(current)))
                db.executemany("INSERT INTO alarms(medicine_id,time,effective_from) VALUES(?,?,?)",
                               [(cursor.lastrowid,t,stamp(current)) for t in times])
                db.commit()
                session.pop("draft",None)
                sync_doses(db)
                flash("Medicine and recurring alarms saved.","success")
                return redirect(url_for("dashboard"))
            except ValueError as error:
                flash(str(error),"error")
        return render_template("schedule.html",draft=draft)

    @app.get("/alarms")
    @login_required
    def alarms():
        db = get_db()
        rows = db.execute("""SELECT a.id AS alarm_id,a.time,a.enabled,m.* FROM alarms a JOIN medicines m ON m.id=a.medicine_id
                             WHERE m.user_id=? AND m.active=1 AND m.end_date>=? AND a.deleted=0
                             ORDER BY m.name,a.time""",(g.patient["id"],date.today().isoformat())).fetchall()
        return render_template("alarms.html",alarms=rows)

    @app.post("/alarms/<int:aid>")
    @login_required
    def edit_alarm(aid):
        db = get_db()
        row = db.execute("""SELECT a.*, m.user_id,m.active FROM alarms a JOIN medicines m ON m.id=a.medicine_id
                            WHERE a.id=? AND m.user_id=? AND a.deleted=0""",(aid,g.patient["id"])).fetchone()
        if row is None:
            abort(404)
        action = request.form.get("action")
        if action not in ("toggle","edit","delete"):
            abort(400)
        try:
            newtime = row["time"]
            if action=="edit":
                newtime=value("time",5)
                if not re.fullmatch(r"\d{2}:\d{2}",newtime):
                    raise ValueError("Select a valid time.")
                time.fromisoformat(newtime)
            if action=="delete":
                # Soft-delete: preserve previously recorded history.
                db.execute("UPDATE alarms SET enabled=0,deleted=1 WHERE id=?",(aid,))
            elif action=="toggle":
                db.execute("UPDATE alarms SET enabled=?,effective_from=? WHERE id=?",(1-row["enabled"],stamp(datetime.now()),aid))
            else:
                db.execute("UPDATE alarms SET time=?,effective_from=? WHERE id=?",(newtime,stamp(datetime.now()),aid))
            # Cancel only future unresponded doses. Avoid inventing past occurrences after an edit.
            cutoff = stamp(datetime.now())
            db.execute("""DELETE FROM doses WHERE alarm_id=? AND status='Pending' AND scheduled_at>?""",(aid,cutoff))
            # Record new/edited alarms from the moment of edit rather than backfilling.
            db.commit()
            sync_doses(db)
            flash("Alarm updated.","success")
        except (ValueError,sqlite3.IntegrityError):
            db.rollback()
            flash("Choose a valid time not already used for this medicine.","error")
        return redirect(url_for("alarms"))

    @app.post("/medicines/<int:mid>/archive")
    @login_required
    def archive(mid):
        medicine(mid)
        db = get_db()
        db.execute("UPDATE medicines SET active=0 WHERE id=?",(mid,))
        db.execute("DELETE FROM doses WHERE medicine_id=? AND status='Pending' AND scheduled_at>?",
                   (mid,stamp(datetime.now())))
        db.commit()
        flash("Medicine archived; recorded history remains available.","success")
        return redirect(url_for("dashboard"))

    @app.get("/api/reminders")
    @login_required
    def reminder_api():
        db=get_db()
        sync_doses(db)
        current=stamp(datetime.now())
        rows=db.execute("""SELECT d.id,d.name,d.dosage,d.food,d.scheduled_at,d.snoozed_until FROM doses d
                           JOIN medicines m ON m.id=d.medicine_id
                           WHERE m.user_id=? AND d.status IN ('Pending','Snoozed')
                           AND COALESCE(d.snoozed_until,d.scheduled_at)<=? ORDER BY d.scheduled_at""",
                        (g.patient["id"],current)).fetchall()
        return jsonify([dict(row) for row in rows])

    @app.post("/api/doses/<int:did>")
    @login_required
    def dose_action(did):
        row=mine_dose(did)
        action=request.form.get("action")
        if action not in ("Taken","Missed","Snoozed"):
            return jsonify(error="Invalid action"),400
        current=datetime.now()
        if row["status"] not in ("Pending","Snoozed","Unconfirmed") or row["scheduled_at"]>stamp(current):
            return jsonify(error="This dose is not due or has already been recorded."),409
        if action=="Snoozed" and (row["status"]=="Unconfirmed" or row["snoozes"]>=3 or
                                 (row["snoozed_until"] and row["snoozed_until"]>stamp(current))):
            return jsonify(error="Snooze is unavailable for this dose."),409
        db=get_db()
        until=stamp(current+timedelta(minutes=5)) if action=="Snoozed" else None
        cursor = db.execute("""UPDATE doses SET status=?,snoozed_until=?,snoozes=snoozes+?,
                      responded_at=? WHERE id=? AND status=? AND snoozes=?""",
                            (action,until,int(action=="Snoozed"),stamp(current),did,row["status"],row["snoozes"]))
        db.commit()
        if cursor.rowcount != 1:
            return jsonify(error="Dose changed. Refresh and try again."),409
        return jsonify(ok=True,status=action)

    @app.get("/history")
    @login_required
    def history():
        db=get_db()
        sync_doses(db)
        period=request.args.get("period","week")
        if period not in ("today","week","all"):
            period="week"
        earliest = date.today() if period=="today" else date.today()-timedelta(days=6)
        query="""SELECT d.* FROM doses d JOIN medicines m ON m.id=d.medicine_id
                 WHERE m.user_id=? AND d.scheduled_at<=?"""
        args=[g.patient["id"],stamp(datetime.now())]
        if period!="all":
            query+=" AND date(d.scheduled_at)>=?"
            args.append(earliest.isoformat())
        rows=db.execute(query+" ORDER BY d.scheduled_at DESC",args).fetchall()
        counts={s:sum(r["status"]==s for r in rows) for s in ("Taken","Missed","Unconfirmed","Snoozed","Pending")}
        denom=counts["Taken"]+counts["Missed"]
        adherence=round(100*counts["Taken"]/denom) if denom else None
        return render_template("history.html",doses=rows,counts=counts,adherence=adherence,period=period)

    @app.route("/risk",methods=["GET","POST"])
    @login_required
    def risk():
        result=None
        selected={}
        if request.method=="POST":
            try:
                selected=dict(name=value("name",120),dosage=value("dosage",120),daily=integer("daily",1,6),
                              missed=integer("missed",0,84),days=integer("days",0,14))
                if not selected["name"] or not selected["dosage"]:
                    raise ValueError("Enter the medicine and prescribed dosage.")
                result=predict_risk(selected["daily"],selected["missed"],selected["days"])
            except (ValueError,RuntimeError,FileNotFoundError) as error:
                flash(str(error),"error")
        return render_template("risk.html",result=result,selected=selected)

    @app.route("/profile",methods=["GET","POST"])
    @login_required
    def profile():
        if request.method=="POST":
            try:
                name,age=value("name",80),integer("age",1,120)
                if not name:
                    raise ValueError("Enter your name.")
                db=get_db()
                db.execute("UPDATE users SET name=?,age=? WHERE id=?",(name,age,g.patient["id"]))
                db.commit()
                flash("Profile saved.","success")
                return redirect(url_for("profile"))
            except ValueError as error:
                flash(str(error),"error")
        return render_template("profile.html")

    @app.route("/settings",methods=["GET","POST"])
    @login_required
    def settings():
        if request.method=="POST":
            try:
                voice, voice_name, ringtone, theme = value("voice",10),value("voice_name",200),value("ringtone",10),value("theme",10)
                cg_name,cg_email=value("caregiver_name",80),value("caregiver_email",150)
                consent=int(bool(request.form.get("caregiver_consent")))
                after,grace=integer("alert_after",1,10),integer("grace_minutes",5,120)
                if voice not in ("male","female") or ringtone not in RINGTONES or theme not in ("light","dark"):
                    raise ValueError("Choose valid reminder settings.")
                if (cg_email and not email_ok(cg_email)) or (consent and (not cg_name or not cg_email)):
                    raise ValueError("Enter caregiver name and valid email before enabling alerts.")
                db=get_db()
                db.execute("""UPDATE users SET voice=?,voice_name=?,ringtone=?,theme=?,caregiver_name=?,
                              caregiver_email=?,caregiver_consent=?,alert_after=?,grace_minutes=? WHERE id=?""",
                           (voice,voice_name,ringtone,theme,cg_name,cg_email,consent,after,grace,g.patient["id"]))
                db.commit()
                flash("Settings saved.","success")
                return redirect(url_for("settings"))
            except ValueError as error:
                flash(str(error),"error")
        alerts=get_db().execute("SELECT * FROM notifications WHERE user_id=? ORDER BY sent_at DESC LIMIT 30",(g.patient["id"],)).fetchall()
        return render_template("settings.html",alerts=alerts)

    @app.errorhandler(400)
    @app.errorhandler(401)
    @app.errorhandler(404)
    @app.errorhandler(413)
    def handle_error(error):
        return render_template("error.html",message=error.description,code=error.code),error.code

    return app

if __name__=="__main__":
    app=create_app()
    start_worker(app)
    app.run(host="127.0.0.1",port=5000,debug=False,use_reloader=False)
