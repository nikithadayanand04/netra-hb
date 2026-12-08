"""Blood-count (CBC) model from the public CBC tables: Lucknow, Noakhali, Chattogram, Yemen (+ ferritin), Iraq, NHANES.

These are lab values, not photos, so they cannot improve the camera Screen; they give a second, lab-report model:
  1. anaemia from the red-cell indices WITHOUT Hb or haematocrit (RBC, MCV, MCH, MCHC, RDW, age, sex), useful when a
     report or a point-of-care counter gives indices but the Hb field is missing or doubtful;
  2. iron deficiency (ferritin < 15 ng/mL, WHO) where ferritin exists (Yemen set).

1. Download each table and put it (csv / xlsx / NHANES .xpt) in data/external/<key>/  (keys in scripts.ingest_external)
2. python -m scripts.train_cbc
Output: outputs/external/cbc_harmonised.csv, outputs/models/cbc_anaemia.joblib, outputs/results/cbc_models.json
"""
from __future__ import annotations

import json

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sklearn.metrics import roc_auc_score

import config
from scripts.ingest_external import EXT_DATA, REGISTRY, who_cutoff

ALIASES = {
    "hb": ("hb", "hgb", "haemoglobin", "hemoglobin", "lbxhgb"),
    "hct": ("hct", "pcv", "haematocrit", "hematocrit", "lbxhct"),
    "rbc": ("rbc", "red blood cell", "lbxrbcsi"),
    "mcv": ("mcv", "lbxmcvsi"),
    "mch": ("mch", "lbxmchsi"),
    "mchc": ("mchc", "lbxmc"),
    "rdw": ("rdw", "rdw-cv", "rdw_cv", "lbxrdw"),
    "ferritin": ("ferritin", "sf", "serum ferritin", "lbxfer"),
    "age": ("age", "ridageyr"),
    "sex": ("sex", "gender", "riagendr"),
}
FEATURES = ["rbc", "mcv", "mch", "mchc", "rdw", "age", "male"]


def pick(columns, names):
    low = {c: str(c).strip().lower() for c in columns}
    for n in names:   # exact name first, then prefix (e.g. "MCV (fL)")
        for c, l in low.items():
            if l == n:
                return c
    for n in names:
        for c, l in low.items():
            if l.startswith(n + " ") or l.startswith(n + "(") or l.startswith(n + "_"):
                return c
    return None


def read_any(path):
    if path.suffix.lower() == ".xpt":
        return {"": pd.read_sas(path, format="xport")}
    if path.suffix.lower() == ".csv":
        return {"": pd.read_csv(path)}
    return pd.read_excel(path, sheet_name=None)


def harmonise() -> pd.DataFrame:
    rows = []
    for key, (kind, _, link) in REGISTRY.items():
        if kind != "cbc":
            continue
        root = EXT_DATA / key
        if not root.exists():
            print(f"{key:20s} missing: download {link} to {root.relative_to(config.ROOT)}")
            continue
        n = 0
        for f in [p for p in root.rglob("*") if p.suffix.lower() in (".csv", ".xlsx", ".xls", ".xpt")]:
            for df in read_any(f).values():
                cols = {k: pick(df.columns, v) for k, v in ALIASES.items()}
                if cols["hb"] is None:
                    continue
                out = pd.DataFrame({k: pd.to_numeric(df[c], errors="coerce") if c is not None and k != "sex"
                                    else (df[c] if c is not None else np.nan) for k, c in cols.items()})
                s = out["sex"].astype(str).str.strip().str.lower()
                out["male"] = np.where(s.str[:1].isin(["m", "1"]), 1.0, np.where(s.str[:1].isin(["f", "2"]), 0.0, np.nan))
                out.loc[out["hb"] > 30, "hb"] /= 10          # g/L -> g/dL
                out["source"] = key
                rows.append(out.dropna(subset=["hb"]))
                n += out["hb"].notna().sum()
        print(f"{key:20s} {n} rows")
    if not rows:
        return pd.DataFrame()
    d = pd.concat(rows, ignore_index=True)
    d["cutoff"] = [who_cutoff(a, "m" if m == 1 else "f" if m == 0 else None) for a, m in zip(d["age"], d["male"])]
    d["anaemic"] = (d["hb"] < d["cutoff"]).astype(int)
    d["iron_deficient"] = np.where(d["ferritin"].notna(), (d["ferritin"] < 15).astype(float), np.nan)
    return d


def fit(d: pd.DataFrame, target: str) -> dict | None:
    d = d.dropna(subset=[target])
    if len(d) < 50 or d[target].nunique() < 2:
        return None
    X, y = d[FEATURES].to_numpy(float), d[target].to_numpy(int)
    model = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.05, class_weight="balanced",
                                           random_state=config.SEED)
    p = cross_val_predict(model, X, y, cv=StratifiedKFold(5, shuffle=True, random_state=config.SEED),
                          method="predict_proba")[:, 1]
    return {"model": model.fit(X, y), "features": FEATURES, "n": int(len(y)), "positives": int(y.sum()),
            "cv_roc_auc": float(roc_auc_score(y, p))}


def main() -> None:
    d = harmonise()
    if d.empty:
        print("No CBC tables found yet: nothing trained.")
        return
    (config.OUT_DIR / "external").mkdir(parents=True, exist_ok=True)
    d.to_csv(config.OUT_DIR / "external" / "cbc_harmonised.csv", index=False)
    report = {}
    for target in ("anaemic", "iron_deficient"):
        r = fit(d, target)
        if r is None:
            report[target] = "not enough rows"
            continue
        joblib.dump(r, config.OUT_DIR / "models" / f"cbc_{target}.joblib", compress=3)
        report[target] = {k: v for k, v in r.items() if k != "model"}
        print(f"{target}: n={r['n']} positives={r['positives']} CV ROC-AUC {r['cv_roc_auc']:.3f}")
    (config.OUT_DIR / "results" / "cbc_models.json").write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
