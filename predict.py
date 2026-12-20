"""Part 2 — Load the locally trained classifier and predict from new records."""
from pathlib import Path
import joblib
import pandas as pd
import json
import sklearn
from train_model import FEATURES

BASE = Path(__file__).resolve().parent
_model = None

def predict_risk(daily, missed, days):
    global _model
    if not (1 <= daily <= 6 and 0 <= days <= 14 and
            (missed == 0 if days == 0 else days <= missed <= daily * days)):
        raise ValueError("Enter 1–6 daily doses, 0–14 affected days, and a consistent missed-dose count.")
    if _model is None:
        meta = json.loads((BASE / "models/metadata.json").read_text())
        if meta["sklearn_version"] != sklearn.__version__:
            raise RuntimeError("Model version mismatch. Run py -3.11 train_model.py and restart.")
        _model = joblib.load(BASE / "models/model.joblib")
    record = pd.DataFrame([[daily, missed, days]], columns=FEATURES)
    return str(_model.predict(record)[0])
