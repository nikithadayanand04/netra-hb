"""Retrain the three Screen models (eye, palm, nail) so phone-camera photos of healthy people stop coming out Refer.

    python -m scripts.train_robust            # full run (~5-10 min), writes outputs/models/screen_*.joblib
    python -m scripts.train_robust --quick    # smaller synthetic set, for a fast check

Data, per site:
  real rows    CP-AnemiC eyelids (220, Hb labels), Ghana palms (522) and nails (530), plus every external dataset
               that scripts.ingest_external has turned into outputs/external/features_<dataset>_<site>.csv
  synthetic    for every real row: K_TRAIN camera-shifted copies (netra.camera_aug: exposure, white balance, tone,
               saturation, noise) and SMOTE-style same-class interpolations; image-level copies from
               outputs/external/aug_*.csv when ingest had the raw images

Honest evaluation: 5-fold grouped cross-validation. Synthetic rows are generated from the training fold only and are
never scored; every score is on real held-out rows, both as they are ("clean") and as a different phone would see
them ("camera-shifted", independent random cameras). The old model's recipe is scored the same way for comparison.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import AdaBoostClassifier, RandomForestClassifier, VotingClassifier
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.neighbors import KNeighborsClassifier, NearestNeighbors
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeClassifier

import config
from netra.camera_aug import augment_row_features, interpolate_same_class, proxy_cloud, normalise_exposure
from netra.features import colour_features
from netra.robust import RobustScreen
from netra.synthetic import GENERATORS

COLS = list(config.CANDIDATE_FEATURES)
MODELS = config.OUT_DIR / "models"
EXTERNAL = config.OUT_DIR / "external"
RESULTS = config.OUT_DIR / "results"
SITE_CSV = {"eye": config.FEATURES_CSV,
            "palm": config.OUT_DIR / "features_ghana_palm.csv",
            "nail": config.OUT_DIR / "features_ghana_nail.csv"}
TARGET_PATIENTS = 3000   # real + synthetic patients per site (before camera-shifted copies); 1000 before Dec 2026
MIN_SENS = 0.75     # the threshold keeps at least this sensitivity on out-of-fold rows ...
GENERATOR = "smote"  # synthetic patient generator: smote, gmm or mix (set by --generator)
HB_BINS = 10        # ... and within that, the best balance of sensitivity and specificity (Youden's J)


# ---------------------------------------------------------------- data
def load_site(site: str) -> pd.DataFrame:
    frames = []
    base = pd.read_csv(SITE_CSV[site])
    base["source"] = "cp_anemic" if site == "eye" else f"ghana_{site}"
    frames.append(base)
    for f in sorted(EXTERNAL.glob(f"features_*_{site}.csv")) if EXTERNAL.exists() else []:
        ext = pd.read_csv(f)
        ext["source"] = f.stem.removeprefix("features_").removesuffix(f"_{site}")
        frames.append(ext)
    df = pd.concat(frames, ignore_index=True)
    df = df.dropna(subset=COLS + ["label"]).reset_index(drop=True)
    if "cv_group" not in df or df["cv_group"].isna().any():
        df["cv_group"] = df.get("cv_group", pd.Series(index=df.index, dtype=object))
        df["cv_group"] = df["cv_group"].fillna(pd.Series(df.index.astype(str), index=df.index))
    df["cv_group"] = df["source"] + ":" + df["cv_group"].astype(str)
    if "shared_group" in df:   # same child / same image as a row of another dataset: one group across datasets
        shared = df["shared_group"].fillna("").astype(str)
        df["cv_group"] = np.where(shared != "", shared, df["cv_group"])
    df["label"] = df["label"].astype(int)
    if "hb" not in df:
        df["hb"] = np.nan
    return df


def image_level_aug(site: str) -> pd.DataFrame | None:
    files = sorted(EXTERNAL.glob(f"aug_*_{site}.csv")) if EXTERNAL.exists() else []
    if not files:
        return None
    out = []
    for f in files:
        d = pd.read_csv(f)
        d["cv_group"] = f.stem.removeprefix("aug_").removesuffix(f"_{site}") + ":" + d["cv_group"].astype(str)
        if "shared_group" in d:
            shared = d["shared_group"].fillna("").astype(str)
            d["cv_group"] = np.where(shared != "", shared, d["cv_group"])
        out.append(d)
    return pd.concat(out, ignore_index=True)


def normalised_clean(row: dict, site: str, rng) -> np.ndarray:
    """A real row as it looks after the live exposure normalisation (feature delta on its proxy cloud)."""
    cloud = proxy_cloud(row, rng)
    f = lambda px: np.array([colour_features(px[None], np.ones((1, len(px)), bool))[c] for c in COLS])
    return np.array([row[c] for c in COLS]) + f(normalise_exposure(cloud, site)) - f(cloud)


def precompute(df: pd.DataFrame, site: str, k_train: int, m_test: int, seed: int, normalise: bool) -> dict:
    """Camera-shifted copies of every real row: k_train for training, m_test (independent cameras) for testing."""
    rng_tr, rng_te = np.random.default_rng(seed), np.random.default_rng(seed + 1000)
    norm = site if normalise else None
    rows = df[COLS].to_dict("records")
    tr = np.stack([augment_row_features(r, COLS, rng_tr, k_train, normalise=norm) for r in rows])
    te = np.stack([augment_row_features(r, COLS, rng_te, m_test, normalise=norm) for r in rows])
    clean = np.stack([normalised_clean(r, site, rng_tr) for r in rows]) if normalise else df[COLS].to_numpy(float)
    return {"train": tr, "test": te, "clean": clean}


# ---------------------------------------------------------------- models
def old_recipe(seed: int):
    """The previous app recipe in plain scikit-learn: soft vote of KNN, AdaBoost and random forest on the real rows
    only, threshold at 80% sensitivity."""
    return VotingClassifier([
        ("knn", make_pipeline(StandardScaler(), KNeighborsClassifier(15, weights="distance"))),
        ("adaboost", AdaBoostClassifier(DecisionTreeClassifier(max_depth=2), n_estimators=200, learning_rate=0.5,
                                        random_state=seed)),
        ("random_forest", RandomForestClassifier(300, min_samples_leaf=3, class_weight="balanced", n_jobs=-1,
                                                 random_state=seed)),
    ], voting="soft")


def sens_floor_threshold(y, p, floor=config.SENS_FLOOR) -> float:
    pos = np.sort(p[y == 1])[::-1]
    return float(pos[int(np.ceil(floor * len(pos))) - 1])


def balanced_threshold(y, p, min_sens=MIN_SENS) -> float:
    """Best Youden's J (sensitivity + specificity - 1) among thresholds that keep sensitivity >= min_sens."""
    best, best_t = -1.0, 0.5
    for t in np.unique(np.quantile(p, np.linspace(0.01, 0.99, 197))):
        pred = p >= t
        sens = (pred & (y == 1)).sum() / max((y == 1).sum(), 1)
        spec = (~pred & (y == 0)).sum() / max((y == 0).sum(), 1)
        if sens >= min_sens and sens + spec - 1 > best:
            best, best_t = sens + spec - 1, float(t)
    return best_t


def rates(y, p, t) -> dict:
    pred = p >= t
    sens = float((pred & (y == 1)).sum() / max((y == 1).sum(), 1))
    spec = float((~pred & (y == 0)).sum() / max((y == 0).sum(), 1))
    return {"roc_auc": float(roc_auc_score(y, p)), "sensitivity": sens, "specificity": spec,
            "balanced_accuracy": (sens + spec) / 2, "healthy_flagged_anaemic": 1 - spec}


def build_train(idx, df, pre, target_total, img_aug, rng, normalise=None, return_synth=False):
    """Real training rows + their camera-shifted copies + synthetic patients up to the target share of
    TARGET_PATIENTS (+ image-level copies from ingest, when the raw photos were available)."""
    X_real, y_real = pre["clean"][idx], df["label"].to_numpy()[idx]
    k = pre["train"].shape[1]
    parts_x, parts_y = [X_real, pre["train"][idx].reshape(-1, len(COLS))], [y_real, np.repeat(y_real, k)]
    n_syn = max(0, int(round(target_total * len(idx) / len(df))) - len(idx))
    synth = None
    if n_syn:
        hb = df["hb"].to_numpy(float)[idx] if df["hb"].notna().any() else None
        synth = GENERATORS[GENERATOR](X_real, y_real, COLS, n_syn, rng, hb=hb, normalise=normalise)
        parts_x.append(synth[COLS].to_numpy(float))
        parts_y.append(synth["label"].to_numpy(int))
    if img_aug is not None:
        keep = img_aug["cv_group"].isin(set(df["cv_group"].iloc[idx]))
        parts_x.append(img_aug.loc[keep, COLS].to_numpy(float))
        parts_y.append(img_aug.loc[keep, "label"].to_numpy(int))
    X, y = np.vstack(parts_x), np.concatenate(parts_y)
    # real rows together count as much as all synthetic rows together: synthetic data widens, never replaces, them
    w = np.where(np.arange(len(y)) < len(y_real), (len(y) - len(y_real)) / len(y_real), 1.0)
    return (X, y, w, synth) if return_synth else (X, y, w)


# ---------------------------------------------------------------- per site
def run_site(site: str, args) -> dict:
    t0 = time.time()
    df = load_site(site)
    y, g = df["label"].to_numpy(), df["cv_group"].to_numpy()
    print(f"\n[{site}] real rows {len(df)} (anaemic {y.sum()}), sources {df['source'].value_counts().to_dict()}",
          flush=True)
    img_aug = image_level_aug(site)
    folds = list(StratifiedGroupKFold(config.N_FOLDS, shuffle=True, random_state=config.SEED).split(df, y, g))
    rng = np.random.default_rng(config.SEED)
    m_test = args.m_test

    variants = {}
    pre_raw = precompute(df, site, args.k_train, m_test, config.SEED, normalise=False)
    pre_norm = precompute(df, site, args.k_train, m_test, config.SEED, normalise=True)
    print(f"[{site}] synthetic copies ready ({time.time() - t0:.0f}s)", flush=True)

    # old recipe: real rows only, no camera robustness, no normalisation
    oof_old_clean, oof_old_shift = np.zeros(len(y)), np.zeros((len(y), m_test))
    for tr, te in folds:
        m = old_recipe(config.SEED).fit(pre_raw["clean"][tr], y[tr])
        oof_old_clean[te] = m.predict_proba(pre_raw["clean"][te])[:, 1]
        oof_old_shift[te] = m.predict_proba(pre_raw["test"][te].reshape(-1, len(COLS)))[:, 1].reshape(len(te), -1)
    t_old = sens_floor_threshold(y, oof_old_clean)
    variants["old_model"] = {"threshold": t_old, "clean": rates(y, oof_old_clean, t_old),
                             "camera_shifted": rates(np.repeat(y, m_test), oof_old_shift.ravel(), t_old)}

    for name, pre in (("robust", pre_raw), ("robust_normalised", pre_norm)):
        raw_clean, raw_shift = np.zeros(len(y)), np.zeros((len(y), m_test))
        n_train = 0
        for tr, te in folds:
            X, yy, w = build_train(tr, df, pre, args.target, img_aug, rng,
                                   normalise=site if name == "robust_normalised" else None)
            n_train = max(n_train, len(yy))
            m = RobustScreen(config.SEED, columns=tuple(COLS)).fit(X, yy, sample_weight=w)
            raw_clean[te] = m.raw_proba(pre["clean"][te])
            raw_shift[te] = m.raw_proba(pre["test"][te].reshape(-1, len(COLS))).reshape(len(te), -1)
        cal_y = np.concatenate([y, np.repeat(y, m_test)])
        cal_raw = np.concatenate([raw_clean, raw_shift.ravel()])
        tmp = RobustScreen(config.SEED)
        cal_p = tmp.set_calibration(cal_raw, cal_y)
        thr = balanced_threshold(cal_y, cal_p)
        p_clean, p_shift = cal_p[:len(y)], cal_p[len(y):]
        variants[name] = {"threshold": thr, "train_rows_per_fold": n_train, "calibrator": tmp.calibrator_,
                          "oof_p_clean": p_clean, "oof_raw": cal_raw, "oof_y_all": cal_y,
                          "clean": rates(y, p_clean, thr), "camera_shifted": rates(np.repeat(y, m_test), p_shift, thr)}
        if df["source"].nunique() > 1:   # each dataset scored on its own, so results stay comparable over time
            src = df["source"].to_numpy()
            variants[name]["by_source"] = {
                s_: {"n": int((src == s_).sum()), "clean": rates(y[src == s_], p_clean[src == s_], thr),
                     "camera_shifted": rates(np.repeat(y[src == s_], m_test),
                                             p_shift.reshape(len(y), m_test)[src == s_].ravel(), thr)}
                for s_ in np.unique(src)}
        print(f"[{site}] {name}: clean AUC {variants[name]['clean']['roc_auc']:.3f}, camera-shifted AUC "
              f"{variants[name]['camera_shifted']['roc_auc']:.3f} ({time.time() - t0:.0f}s)", flush=True)

    # pick the variant with the best balanced accuracy on camera-shifted rows (the phone situation)
    choice = max(("robust", "robust_normalised"), key=lambda n: variants[n]["camera_shifted"]["balanced_accuracy"])
    v = variants[choice]
    pre = pre_norm if choice == "robust_normalised" else pre_raw
    X, yy, w, synth = build_train(np.arange(len(y)), df, pre, args.target, img_aug, rng,
                                  normalise=site if choice == "robust_normalised" else None, return_synth=True)
    save_dataset(site, df, pre["clean"], synth)
    model = RobustScreen(config.SEED, columns=tuple(COLS)).fit(X, yy, sample_weight=w)
    model.calibrator_, model.threshold_ = v["calibrator"], v["threshold"]

    bundle = {"model": model, "threshold": v["threshold"], "oof_p": v["oof_p_clean"], "oof_y": y,
              "members": model.members_, "exposure_normalise": choice == "robust_normalised",
              "label_source": ("Hb, WHO < 11 g/dL" if site == "eye" else "folder labels (file names), no Hb")
                              + ("" if df["source"].nunique() == 1 else
                                 "; added datasets: folder labels (file names), no Hb"),
              "trained_on": f"{len(df)} real photos ({', '.join(df['source'].unique())}) + "
                            f"{0 if synth is None else len(synth)} synthetic patients + camera-shifted copies "
                            f"({len(yy)} training rows)",
              "oof_roc_auc": v["clean"]["roc_auc"], "n_synthetic": int(len(yy) - len(df)),
              "n_synthetic_patients": 0 if synth is None else int(len(synth))}
    if site == "eye":
        hb = df["hb"].to_numpy(float)
        ok = ~np.isnan(hb)
        pk, hk = hb_map(v["oof_p_clean"][ok], hb[ok])
        bundle |= {"hb_knots": (pk.tolist(), hk.tolist()),
                   "hb_mae": float(np.mean(np.abs(np.interp(v["oof_p_clean"][ok], pk, hk) - hb[ok])))}
    else:
        bundle |= {"hb_knots": None, "hb_mae": None}
    ref_X = np.vstack([pre["clean"], pre["test"][:, :3].reshape(-1, len(COLS))])   # real + phone-like copies
    bundle |= {"site": site, "input_columns": COLS, "n": len(df), "n_anaemic": int(y.sum()),
               **healthy_reference(df, pre["clean"]), "nn": nn_reference(ref_X)}
    summary = {"chosen": choice, "n_real": len(df), "n_synthetic_patients": bundle["n_synthetic_patients"],
               "n_training_rows_final": int(len(yy)), "generator": GENERATOR, "n_synthetic_final": bundle["n_synthetic"],
               "sources": df["source"].value_counts().to_dict(),
               **{k: {kk: vv for kk, vv in val.items() if kk in ("threshold", "clean", "camera_shifted", "by_source")}
                  for k, val in variants.items()}}
    return {"bundle": bundle, "summary": summary}


def save_dataset(site, df, X_real, synth) -> None:
    """The training dataset as a file: real patients + synthetic patients (synthetic = 1), before camera copies."""
    real = pd.DataFrame(X_real, columns=COLS).assign(label=df["label"].to_numpy(), hb=df["hb"].to_numpy(),
                                                     source=df["source"].to_numpy(), patient_id=df["cv_group"].to_numpy(),
                                                     synthetic=0)
    parts = [real]
    if synth is not None:
        s = synth.copy()
        s["patient_id"] = [f"synthetic_{site}_{i:04d}" for i in range(len(s))]
        s["source"], s["synthetic"] = "synthetic", 1
        s["parent_a"] = df["cv_group"].to_numpy()[s["parent_a"]]
        s["parent_b"] = df["cv_group"].to_numpy()[s["parent_b"]]
        if "hb" not in s:
            s["hb"] = np.nan
        parts.append(s)
    out = config.OUT_DIR / "datasets"
    out.mkdir(parents=True, exist_ok=True)
    pd.concat(parts, ignore_index=True).to_csv(out / f"train_{site}.csv", index=False)


def hb_map(p, hb):
    edges = np.quantile(p, np.linspace(0, 1, HB_BINS + 1))
    idx = np.clip(np.searchsorted(edges, p, side="right") - 1, 0, HB_BINS - 1)
    pk = np.array([np.median(p[idx == b]) for b in range(HB_BINS)])
    hk = np.minimum.accumulate(np.array([np.median(hb[idx == b]) for b in range(HB_BINS)]))
    return pk, hk


def healthy_reference(df, X) -> dict:
    d = pd.DataFrame(X, columns=COLS)
    h, a = d[df["label"].to_numpy() == 0], d[df["label"].to_numpy() == 1]
    return {"quantiles": {c: np.percentile(h[c], np.arange(101)).tolist() for c in COLS},
            "healthy_median": h.median().to_dict(), "anaemic_median": a.median().to_dict()}


def nn_reference(X) -> dict:
    sc = StandardScaler().fit(X)
    Z = sc.transform(X)
    d, _ = NearestNeighbors(n_neighbors=config.NN_K + 1).fit(Z).kneighbors(Z)
    own = d[:, 1:].mean(axis=1)
    return {"mean": sc.mean_, "scale": sc.scale_, "X": Z, "threshold": float(np.percentile(own, config.NN_PCT)),
            "train_distances": own}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true", help="fewer synthetic copies, for a fast check")
    ap.add_argument("--sites", nargs="+", default=["eye", "palm", "nail"])
    ap.add_argument("--no-save", action="store_true")
    ap.add_argument("--target", type=int, default=TARGET_PATIENTS,
                    help="real + synthetic patients per site (default 3000)")
    ap.add_argument("--strength", type=float, default=1.0, help="how different the simulated phones are (0-1.5)")
    ap.add_argument("--generator", choices=list(GENERATORS), default="smote",
                    help="synthetic patients: smote (between two real patients), gmm (Gaussian mixture per class), "
                         "mix (half each)")
    ap.add_argument("--report", default="robust_models.json", help="results file name in outputs/results")
    args = ap.parse_args()
    global GENERATOR
    GENERATOR = args.generator
    ap_target = args.target
    args.k_train, args.m_test = (4, 3) if args.quick else (16, 6)
    args.target = ap_target
    MODELS.mkdir(parents=True, exist_ok=True)
    RESULTS.mkdir(parents=True, exist_ok=True)
    out_path = RESULTS / args.report
    report = json.loads(out_path.read_text()) if out_path.exists() else {}
    report["meta"] = __doc__
    for site in args.sites:
        res = run_site(site, args)
        report[site] = res["summary"]
        s = res["summary"]
        for k in ("old_model", "robust", "robust_normalised"):
            c, sh = s[k]["clean"], s[k]["camera_shifted"]
            print(f"  {k:18s} clean: AUC {c['roc_auc']:.3f} sens {c['sensitivity']:.2f} spec {c['specificity']:.2f}"
                  f" | camera-shifted: AUC {sh['roc_auc']:.3f} sens {sh['sensitivity']:.2f} "
                  f"spec {sh['specificity']:.2f} (healthy flagged {sh['healthy_flagged_anaemic']:.0%})")
        print(f"  chosen: {s['chosen']}")
        if not args.no_save:
            joblib.dump(res["bundle"], MODELS / f"screen_{site}.joblib", compress=3)
        out_path.write_text(json.dumps(report, indent=2, default=float))


if __name__ == "__main__":
    main()
