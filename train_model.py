"""Part 1 — Decision Tree training and evaluation (Week 12 lab pattern).
All records are synthetic. This predicts demo adherence patterns, NOT clinical harm.
"""
from pathlib import Path
import json
import numpy as np
import pandas as pd
import joblib
from sklearn.model_selection import train_test_split
from sklearn.tree import DecisionTreeClassifier, export_text, plot_tree
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, ConfusionMatrixDisplay
import sklearn
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

BASE = Path(__file__).resolve().parent
FEATURES = ["daily_doses", "missed_doses", "days_with_missed_doses"]
LABELS = ["Low", "Medium", "High"]

def make_dataset():
    records = []
    for daily in range(1, 7):
        for days in range(0, 15):
            for missed in ([0] if days == 0 else range(days, daily * days + 1)):
                # Fictional labels reflecting severity of non-adherence patterns only.
                score = missed / daily + days
                risk = "Low" if score <= 4 else "Medium" if score <= 12 else "High"
                records.append((daily, missed, days, risk))
    df = pd.DataFrame(records, columns=FEATURES + ["risk"])
    # Limit the majority class to keep the small demonstration model balanced.
    return pd.concat([g.sample(n=min(len(g), 250), random_state=42)
                      for _, g in df.groupby("risk")]).sample(frac=1, random_state=42).reset_index(drop=True)

def train():
    for folder in ("dataset", "models", "results"):
        (BASE / folder).mkdir(exist_ok=True)
    csv_path = BASE / "dataset" / "adherence.csv"
    if not csv_path.exists():
        make_dataset().to_csv(csv_path, index=False)
    df = pd.read_csv(csv_path).drop_duplicates().reset_index(drop=True)
    X = df[FEATURES]
    y = df["risk"]
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.25, random_state=42, stratify=y)
    model = DecisionTreeClassifier(max_depth=6, min_samples_leaf=2, class_weight="balanced", random_state=42)
    model.fit(X_train, y_train)
    pred = model.predict(X_test)
    report = classification_report(y_test, pred, labels=LABELS, zero_division=0)
    rules = export_text(model, feature_names=FEATURES)
    accuracy = accuracy_score(y_test, pred)
    summary = (f"Synthetic classroom dataset only\nTraining: {X_train.shape}\nTesting: {X_test.shape}\n"
               f"Accuracy: {accuracy:.2%}\n\n{report}\nLearned rules:\n{rules}")
    print(summary)
    (BASE / "results" / "training_results.txt").write_text(summary, encoding="utf-8")
    joblib.dump(model, BASE / "models" / "model.joblib")
    metadata = {"sklearn_version": sklearn.__version__, "accuracy": accuracy,
                "train_count": len(X_train), "test_count": len(X_test), "features": FEATURES}
    (BASE / "models" / "metadata.json").write_text(json.dumps(metadata, indent=2))
    cm = confusion_matrix(y_test, pred, labels=LABELS)
    fig, ax = plt.subplots(figsize=(6, 5))
    ConfusionMatrixDisplay(cm, display_labels=LABELS).plot(ax=ax, cmap="Blues", colorbar=False)
    ax.set_title("Held-out synthetic adherence test set")
    fig.tight_layout()
    fig.savefig(BASE / "results" / "confusion_matrix.png", dpi=150)
    plt.close(fig)
    fig, ax = plt.subplots(figsize=(24, 10))
    plot_tree(model, feature_names=FEATURES, class_names=list(model.classes_),
              filled=True, rounded=True, fontsize=8, ax=ax)
    ax.set_title("SmartDose AI — Decision Tree (illustrative training data)")
    fig.tight_layout()
    fig.savefig(BASE / "results" / "decision_tree.png", dpi=150)
    plt.close(fig)
    print("Model saved as models/model.joblib")
    return model

if __name__ == "__main__":
    train()
