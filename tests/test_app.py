"""Run from the project folder: py -3.11 -m unittest discover -s tests -v"""
import io
import re
import tempfile
import unittest
from unittest.mock import patch
import os
from datetime import date, datetime, timedelta
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from app import create_app
from database import connect
from reminders import stamp, sync_doses, process_email
from predict import predict_risk
from ocr import find_tesseract

class SmartDoseTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.app = create_app({"TESTING":True,"DATABASE":str(Path(self.temp.name)/"test.db"),"SECRET_KEY":"test-only"})
        self.client = self.app.test_client()
        self.register(self.client,"Alex","alex@example.test")

    def tearDown(self):
        self.temp.cleanup()

    def token(self,client,path="/dashboard"):
        r=client.get(path)
        match=re.search(rb'name="csrf-token" content="([^"]+)"',r.data)
        self.assertIsNotNone(match)
        return match.group(1).decode()

    def post(self,client,path,data,token_path="/dashboard",**kw):
        return client.post(path,data={"csrf_token":self.token(client,token_path),**data},**kw)

    def register(self,client,name,email):
        response=self.post(client,"/register",dict(name=name,age=25,email=email,password="safe-demo-pass"),"/register",follow_redirects=True)
        self.assertIn(b"Hello,",response.data)
        return response

    def add(self):
        start=(date.today()+timedelta(days=1)).isoformat()
        r=self.post(self.client,"/medicine/new",dict(name="Demo medicine",dosage="Verified demo dose",frequency=2,
            food="As prescribed",start_date=start,duration=3,verified="on"))
        self.assertEqual(r.location,"/schedule")
        r=self.post(self.client,"/schedule",{"alarm_time":["08:00","20:00"],"verified":"on"})
        self.assertEqual(r.location,"/dashboard")
        with self.app.app_context(),connect() as db:
            row=db.execute("SELECT * FROM medicines").fetchone()
            self.assertEqual(row["frequency"],2)
            alarms=db.execute("SELECT * FROM alarms").fetchall()
            self.assertEqual(len(alarms),2)
            return row["id"],alarms[0]["id"]

    def make_due(self):
        mid,aid=self.add()
        with self.app.app_context(),connect() as db:
            due=stamp(datetime.now()-timedelta(seconds=30))
            cursor=db.execute("""INSERT INTO doses(medicine_id,alarm_id,scheduled_at,name,dosage,food)
                              VALUES(?,?,?,?,?,?)""",(mid,aid,due,"Demo medicine","Verified demo dose","As prescribed"))
            return cursor.lastrowid

    def test_auth_and_password_hash(self):
        with self.app.app_context(),connect() as db:
            row=db.execute("SELECT * FROM users").fetchone()
            self.assertNotEqual(row["password"],"safe-demo-pass")
        self.post(self.client,"/logout",{})
        self.assertEqual(self.client.get("/dashboard").location,"/login")
        r=self.post(self.client,"/login",{"email":"alex@example.test","password":"safe-demo-pass"},"/login",follow_redirects=True)
        self.assertIn(b"Hello, Alex",r.data)

    def test_all_screens_render(self):
        for path in ("/dashboard","/profile","/medicine/new","/prescription","/alarms","/history","/risk","/settings"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code,200)

    def test_schedule_and_recurrence(self):
        mid,aid=self.add()
        with self.app.app_context(),connect() as db:
            future=datetime.combine(date.today()+timedelta(days=3),datetime.min.time())
            sync_doses(db,future)
            count=db.execute("SELECT count(*) FROM doses WHERE medicine_id=?",(mid,)).fetchone()[0]
            self.assertEqual(count,6)
            sync_doses(db,future)
            self.assertEqual(db.execute("SELECT count(*) FROM doses WHERE medicine_id=?",(mid,)).fetchone()[0],6)

    def test_duplicate_alarm_rejected(self):
        self.post(self.client,"/medicine/new",dict(name="Demo",dosage="test",frequency=2,
            food="As prescribed",start_date=date.today().isoformat(),duration=3,verified="on"))
        result=self.post(self.client,"/schedule",{"alarm_time":["08:00","08:00"],"verified":"on"})
        self.assertIn(b"distinct time",result.data)

    def test_due_snooze_and_taken(self):
        did=self.make_due()
        self.assertTrue(any(x["id"]==did for x in self.client.get("/api/reminders").json))
        self.assertEqual(self.post(self.client,f"/api/doses/{did}",{"action":"Snoozed"}).status_code,200)
        self.assertFalse(any(x["id"]==did for x in self.client.get("/api/reminders").json))
        self.assertEqual(self.post(self.client,f"/api/doses/{did}",{"action":"Taken"}).status_code,200)
        self.assertIn(b"Taken",self.client.get("/history?period=today").data)
        self.assertEqual(self.post(self.client,f"/api/doses/{did}",{"action":"Missed"}).status_code,409)

    def test_unconfirmed_then_missed(self):
        did=self.make_due()
        with self.app.app_context(),connect() as db:
            db.execute("UPDATE doses SET scheduled_at=? WHERE id=?",(stamp(datetime.now()-timedelta(minutes=20)),did))
            sync_doses(db)
            self.assertEqual(db.execute("SELECT status FROM doses WHERE id=?",(did,)).fetchone()[0],"Unconfirmed")
        self.assertEqual(self.post(self.client,f"/api/doses/{did}",{"action":"Missed"}).status_code,200)

    def test_other_patient_cannot_access(self):
        did=self.make_due()
        other=self.app.test_client()
        self.register(other,"Sam","sam@example.test")
        self.assertNotIn(b"Demo medicine",other.get("/dashboard").data)
        self.assertEqual(other.get("/api/reminders").json,[])
        self.assertEqual(self.post(other,f"/api/doses/{did}",{"action":"Taken"}).status_code,404)

    def test_csrf(self):
        self.assertEqual(self.client.post("/logout").status_code,400)

    def test_predict(self):
        for inputs,expected in [((1,0,0),"Low"),((2,4,3),"Medium"),((1,10,10),"High")]:
            self.assertEqual(predict_risk(*inputs),expected)
        response=self.post(self.client,"/risk",dict(name="Demo",dosage="test",daily=1,missed=10,days=10))
        self.assertIn(b"High adherence risk",response.data)
        invalid=self.post(self.client,"/risk",dict(name="Demo",dosage="test",daily=1,missed=10,days=1))
        self.assertIn(b"consistent missed-dose count",invalid.data)

    def test_edit_disable_delete_alarm(self):
        mid,aid=self.add()
        r=self.post(self.client,f"/alarms/{aid}",{"action":"edit","time":"09:15"})
        self.assertEqual(r.status_code,302)
        with self.app.app_context(),connect() as db:
            self.assertEqual(db.execute("SELECT time FROM alarms WHERE id=?",(aid,)).fetchone()[0],"09:15")
        self.post(self.client,f"/alarms/{aid}",{"action":"toggle"})
        with self.app.app_context(),connect() as db:
            self.assertEqual(db.execute("SELECT enabled FROM alarms WHERE id=?",(aid,)).fetchone()[0],0)
        self.post(self.client,f"/alarms/{aid}",{"action":"delete"})
        with self.app.app_context(),connect() as db:
            self.assertEqual(db.execute("SELECT deleted FROM alarms WHERE id=?",(aid,)).fetchone()[0],1)

    def test_audio_assets(self):
        import wave
        for ring in ("gentle","chime","bright"):
            for gender in ("male","female"):
                path=Path(__file__).resolve().parents[1]/"static"/"audio"/f"{ring}_{gender}.wav"
                with wave.open(str(path),"rb") as audio:
                    self.assertGreater(audio.getnframes()/audio.getframerate(),3)
                response=self.client.get(f"/static/audio/{ring}_{gender}.wav")
                self.assertEqual(response.status_code,200)
                response.close()

    def test_settings(self):
        response=self.post(self.client,"/settings",dict(voice="male",voice_name="",ringtone="chime",theme="dark",
            caregiver_name="Demo contact",caregiver_email="care@example.test",caregiver_consent="on",alert_after=1,grace_minutes=5),
            follow_redirects=True)
        self.assertIn(b'data-theme="dark"',response.data)
        self.assertIn(b'data-voice="male"',response.data)
        self.assertIn(b'data-ring="chime"',response.data)

    def test_caregiver_email_with_mock_smtp(self):
        did=self.make_due()
        self.post(self.client,f"/api/doses/{did}",{"action":"Missed"})
        self.post(self.client,"/settings",dict(voice="female",voice_name="",ringtone="gentle",theme="light",
            caregiver_name="Test contact",caregiver_email="care@example.test",caregiver_consent="on",alert_after=1,grace_minutes=15))
        with patch.dict(os.environ,{"SMARTDOSE_EMAIL":"sender@example.test","SMARTDOSE_PASSWORD":"fake-app-password"}):
            with patch("reminders.smtplib.SMTP_SSL") as smtp:
                with self.app.app_context(),connect() as db:
                    process_email(db)
                    send = smtp.return_value.__enter__.return_value.send_message
                    send.assert_called_once()
                    self.assertEqual(send.call_args.args[0]["To"],"care@example.test")
                    self.assertEqual(db.execute("SELECT notified FROM doses WHERE id=?",(did,)).fetchone()[0],1)
                    self.assertEqual(db.execute("SELECT count(*) FROM notifications").fetchone()[0],1)
                    process_email(db)
                    send.assert_called_once()

    def test_archive_keeps_history(self):
        did=self.make_due()
        self.post(self.client,f"/api/doses/{did}",{"action":"Taken"})
        with self.app.app_context(),connect() as db:
            mid=db.execute("SELECT medicine_id FROM doses WHERE id=?",(did,)).fetchone()[0]
        self.post(self.client,f"/medicines/{mid}/archive",{})
        with self.app.app_context(),connect() as db:
            self.assertEqual(db.execute("SELECT active FROM medicines WHERE id=?",(mid,)).fetchone()[0],0)
            self.assertEqual(db.execute("SELECT status FROM doses WHERE id=?",(did,)).fetchone()[0],"Taken")

    @unittest.skipUnless(find_tesseract(),"Tesseract not installed")
    def test_ocr_printed_demo(self):
        im=Image.new("RGB",(1000,250),"white")
        draw=ImageDraw.Draw(im)
        font=ImageFont.load_default(size=48)
        draw.text((35,70),"DemoMed 25 mg",font=font,fill="black")
        buf=io.BytesIO();im.save(buf,format="PNG");buf.seek(0)
        response=self.post(self.client,"/prescription",{"prescription":(buf,"demo.png")},content_type="multipart/form-data")
        self.assertEqual(response.status_code,200)
        self.assertIn(b"DemoMed",response.data)
        self.assertIn(b"Verify prescription details",response.data)

if __name__=="__main__":
    unittest.main()
