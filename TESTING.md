# SmartDose AI — Manual demonstration and testing guide

Use a fictional patient and medicine, not an actual prescription.

## Start
1. Open the project folder in VS Code.
2. Run `py -3.11 -m pip install -r requirements.txt`, then `py -3.11 train_model.py` and `py -3.11 app.py`.
3. Visit http://127.0.0.1:5000.

## Functional demonstration
| Test | Action | Expected outcome |
|---|---|---|
| Registration | Create Demo Patient, age 23, demo@example.test, a password at least 8 characters | Profile and dashboard show the patient |
| Login | Sign out and sign back in | Same profile and data |
| Manual entry | Add fictional "DemoMed", dose "Verified demo dose", frequency 2, start today, duration 3 days | Two alarm-time inputs |
| Scheduling | Select an alarm 1–2 minutes ahead, plus a different later time, then confirm | Recurring times saved |
| Validation | Try duplicate alarm times | Validation message, no duplicate alarm |
| Sound settings | Choose gentle/chime/bright; preview; choose male or female and a matching installed voice | Selected sound plays, system voice if available |
| Reminder | Click Enable alarm sound and wait with tab and server open | Modal shows name and dose; selected ringtone and voice |
| Snooze | Click Snooze 5 min | History shows Snoozed; reminder reappears when due if server and tab remain active |
| Taken | Tap Taken on a due alarm or in History | History shows Taken |
| Missed | Create another fictional dose, wait until due, click Missed | History shows Missed |
| Unconfirmed | Set grace to 5 min; let a fictional dose pass without responding | Unconfirmed (not automatic Missed) |
| OCR | Upload samples/demo_prescription.png after installing Tesseract | Editable detected text; verify details manually |
| Risk: Low | Any fictional name/dose; daily 1, missed 0, days 0 | Low adherence risk |
| Risk: Medium | Daily 2, missed 4, days 3 | Medium adherence risk |
| Risk: High | Daily 1, missed 10, days 10 | High adherence risk |
| Risk validation | Daily 1, missed 10, days 1 | Inconsistent input rejected |
| Isolation | Register a second fictional account | First account's medicine history and alarms are not shown |
| Caregiver | Set threshold 1, consent, add test email, configure SMTP and mark a test dose Missed | Alert to consenting test recipient; notification history shows successful send |
| Persistence | Stop server and restart, then log in | Profile, recurring alarms and history preserved |

## Automatic tests
`py -3.11 -m unittest discover -s tests -v`

Tests check authentication, password hashing, CSRF, main routes, recurring schedules, duplicate times, Snooze/Taken/Missed, unconfirmed timeout, profile isolation, risk prediction, edit/toggle/delete, archive/history retention, settings, OCR, and mock caregiver SMTP.
Read results/functional_tests.txt for the actual build-environment test output.

## Demo explanation
The 75/25 split, DecisionTreeClassifier, accuracy and Joblib follow Week 12. The Flask form validates new inputs; predict.py produces a DataFrame with the same features used during training and calls the loaded model. SQLite stores users, medicine schedules, dose occurrences and notifications. JavaScript polls the Flask reminders API. Background APScheduler maintains reminders while the server runs. Model accuracy describes only synthetic held-out scenarios.
