# SmartDose AI
**Air University, Kamra Campus · BSCS-5B · Artificial Intelligence Project**  
**Group members:** Abdullah Masood (245378), Muhammad Bilal (245410)

A working local academic prototype adapted from the provided **Week_12.zip** and **Problem-Statement.docx**. It uses actual supervised Decision Tree training and Flask prediction, with patient accounts and recurring reminder management. All model data and tests are fictional.

## 1. Run on Windows 11 / VS Code

Python 3.11 is required. Restart VS Code after installing Python.

1. Extract the ZIP. Open the **inner SmartDose-AI** folder in VS Code (the folder containing app.py, train_model.py, requirements.txt).
2. Open Terminal > New Terminal and run these commands individually:

```powershell
dir
py -3.11 --version
py -3.11 -m pip install -r requirements.txt
py -3.11 train_model.py
py -3.11 app.py
```

3. Open http://127.0.0.1:5000 in Chrome or Edge.
4. Create your patient profile with name, age, email and password (minimum 8 characters). Use fictional details for testing.

You can also double-click **INSTALL_AND_RUN.bat** on Windows to install dependencies, train the model and start Flask from the correct folder. The next time, double-click **RUN.bat** or run `py -3.11 app.py`. No virtual environment activation is necessary.

If the launcher `py` is not available, check `python --version`, or use the installed executable directly in PowerShell:

```powershell
& "$env:LOCALAPPDATA\Programs\Python\Python311\python.exe" -m pip install -r requirements.txt
& "$env:LOCALAPPDATA\Programs\Python\Python311\python.exe" train_model.py
& "$env:LOCALAPPDATA\Programs\Python\Python311\python.exe" app.py
```

If requirements.txt cannot be found, run `dir` and `Get-ChildItem -Recurse -Filter requirements.txt`. Change into the folder containing the file before running the commands.

To stop Flask, press Ctrl+C in the terminal. SQLite creates its database in instance/ automatically. Do not delete it if you want to preserve profiles/history. The app is designed for a single local server and local timezone; do not expose it publicly.

## 2. Workflow

1. Register -> sign in -> dashboard.
2. Add medicine or scan prescription. Enter verified medicine name, dose, **prescribed daily frequency**, food instructions, start date and duration.
3. Confirm verification. The app opens the alarm scheduling screen and generates one time input per prescribed daily dose. Choose distinct times from the verified instructions. No timing or dose is medically inferred.
4. Save. View and edit reminders in the Reminders section. Disable or delete a reminder without deleting past history; archive medicines to cancel future scheduled reminders.
5. On any signed-in page, click **Enable alarm sound**. Keep the tab open, computer awake, volume on, and Flask running. When a dose is due, an onscreen modal shows its name, dose and instructions. The app plays the chosen WAV ringtone and a male/female spoken prompt "Aap ki medicine ka time ho gaya hai". It uses installed speech synthesis when available to announce the medicine name and dose.
6. Click Taken, Snooze (5 minutes, up to 3 times) or Missed. History records the response. If no response is recorded after the configurable grace period, the dose is marked Unconfirmed (not proof of missed medication). You can later confirm it in History.
7. Select Settings to customize ringtone, male/female voice preference, installed voice, light/dark mode and optional caregiver alerts.
8. Open AI risk predictor to enter medicine, verified dosage, prescribed frequency, missed-dose count and days with missed doses during a 14-day window. The patient's age is shown from their profile. The model predicts Low/Medium/High **adherence-pattern risk**, not clinical danger.

## 3. Optional prescription OCR

OCR uses Tesseract (a separate native program; not a model trained in this project) and Pillow for preprocessing. Install the Windows version of Tesseract OCR from a trusted distribution, such as the UB Mannheim Windows build. You can use `winget search Tesseract` to locate a package, then install the appropriate trusted result. Restart VS Code and verify:

```powershell
tesseract --version
```

The app automatically checks PATH and common installation locations. If required, set the exact installed executable path before starting Flask:

```powershell
$env:TESSERACT_CMD = "C:\Program Files\Tesseract-OCR\tesseract.exe"
py -3.11 app.py
```

Use samples/demo_prescription.png for a safe, fictional printed OCR demonstration. The app extracts raw text and candidate medicine/dosage into editable fields; you must enter verified frequency, dates and instructions manually. Do not rely on OCR for handwritten prescriptions. Real handwriting recognition requires representative labeled handwriting data and validation and is outside this version. Uploaded images are processed temporarily and not retained. Manual entry works without Tesseract.

## 4. Optional caregiver emails

In Settings, provide a consenting caregiver's name and email, check the consent box and choose how many missed or unconfirmed doses trigger an alert. Choose the grace period separately. Set environment variables in the VS Code terminal **before running app.py**. For Gmail, use an app password if your account supports it, not your normal password.

```powershell
$env:SMARTDOSE_EMAIL="your-sender@gmail.com"
$env:SMARTDOSE_PASSWORD="your-app-password"
py -3.11 app.py
```

No real credentials are included. The background APScheduler job checks every 30 seconds, generates stored schedule occurrences, marks overdue unanswered doses Unconfirmed, and sends a generic alert after the configured threshold. Successful alerts are recorded to prevent duplicates during normal operation; SMTP failures remain unsent for retry. Email delivery needs working internet and SMTP credentials. Use only consenting test recipients. If disabled or not configured, all local records and reminders still work.

## 5. Model training (Week 12 style)

The original Week_12 lab uses Pandas -> features/labels -> train_test_split -> DecisionTreeClassifier -> accuracy_score/export_text -> joblib -> Flask. SmartDose uses that same flow.

- **Dataset:** dataset/adherence.csv (573 unique synthetic scenarios, 3 numerical features).
- **Features:** daily_doses, missed_doses, days_with_missed_doses.
- **Label:** Low, Medium or High (fictional adherence pattern label). Dataset generation enumerates valid input combinations, assigns an illustrative score, and samples classes. It is not clinical data. No categorical input encoding is required because each actual model feature is numerical. Medicine, dosage and age are context only; they are not used to infer medicine-specific danger.
- **Training/testing:** 429 train and 144 held-out test records, stratified 75%/25%.
- **Algorithm:** DecisionTreeClassifier(max_depth=6, min_samples_leaf=2, class_weight="balanced", random_state=42).
- **Result:** 95.14% accuracy on this synthetic split. Read results/training_results.txt for actual metrics and rules; see results/confusion_matrix.png and results/decision_tree.png.
- **Persistence:** models/model.joblib + models/metadata.json. The shipped model was trained with scikit-learn 1.8.0. Retrain locally to match your environment. Flask calls predict.py, which loads the trained model and calls model.predict() on a Pandas DataFrame. No if/else at prediction time assigns the class.
- **Input scope:** 1–6 prescribed daily doses, 0–14 affected days; missed doses must be consistent with the frequency and days. The model cannot determine the health consequences of missing a specific medication.

## 6. Main files

| File | Purpose |
| --- | --- |
| app.py | Flask routes, login, registration, medicine workflow, settings, APIs, history |
| database.py | SQLite schema, connection and ownership-linked records |
| reminders.py | Recurring dose generation, APScheduler background job and SMTP |
| ocr.py | Optional local image processing and OCR |
| train_model.py | Dataset generation, Decision Tree training and evaluation |
| predict.py | Prediction using saved Joblib model |
| templates/ | Jinja HTML pages |
| static/css/app.css | Responsive healthcare interface and themes |
| static/js/app.js | Reminder popup, audio playback, speech synthesis and controls |
| static/audio/ | Three original synthesized WAV alarm tones and bundled male/female spoken prompt variants |
| dataset/ | Synthetic training CSV |
| models/ | Trained classifier and metadata |
| results/ | Training metrics, decision tree, confusion matrix and tests |
| tests/test_app.py | Automated functional tests |
| samples/ | Fictional prescription to test OCR |
| instance/ | Database and secret created automatically at first startup |

The implementation keeps the simpler Week 12 style: direct SQLite (Python sqlite3), Flask sessions and Werkzeug password hashing, HTML/CSS/JS without heavy frontend dependencies, Pillow + local Tesseract, and APScheduler. Flask-Login, SQLAlchemy, Bootstrap, Chart.js and OpenCV are not required in this implementation. The frontend includes custom responsive CSS and CSS-based history charts; no CDN is required.

## 7. Testing

Run:
```powershell
py -3.11 -m unittest discover -s tests -v
```

See TESTING.md for step-by-step demonstration. Automated tests use temporary databases; email send is mocked (no real emails), OCR uses a fictional printed sample, not handwritten medical data. The app was tested on Python 3.12 / Flask 3.1 / scikit-learn 1.8 in the build environment; the pinned libraries support Python 3.11 but the exact Windows environment was not available for verification. A real loopback HTTP login response, all Flask routes and WAV files were checked. Chromium was unavailable in the build environment (download blocked), so rendered browser interaction, sound playback, system voices and real SMTP delivery must be tested on your computer.

## 8. Safety and limitations

- Academic prototype only. Do not use real patient records; not clinically validated or production-secure.
- The app does not verify actual swallowing. Taken/Missed are user-reported; timeout creates Unconfirmed.
- Browser timers can be throttled and sound may be blocked. Alerts do not reliably work with the tab/browser closed, screen locked, computer asleep or server stopped.
- Bundled male and female voice fallback WAVs are generated with Flite US English RMS/SLT voices; Roman Urdu pronunciation is approximate. Web Speech API voice availability and gender matching depend on the installed browser/OS voices. Select an explicit installed voice when available and preview before use. Dynamic medicine-name and dose speech needs an installed system voice; details are always displayed in the popup.
- Prescription OCR is optional and not reliable on handwriting. No dosage adjustment, extra-dose recommendation or clinically validated prediction is made.
- Schedules are local time and designed for one machine. Date, frequency and treatment length are limited for the classroom demo. Changing/disable/delete alarms do not modify the actual doctor's prescription.
