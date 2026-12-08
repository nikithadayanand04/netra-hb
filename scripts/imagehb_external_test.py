"""External test of the saved Screen models on the public ImageHB sample (Indian children, measured Hb).

    python -m scripts.imagehb_external_test "<ImageHB sample folder>" [--overlays <dir>]

Source: ImageHB sample (https://bdtd.github.io/ImageHB, Google Drive "DATASET SAMPLE"), 26 children with a full
blood count. Licence not stated by the authors: used here for research evaluation only, not for training.

The photos are uncropped phone photos, so the tissue is selected the way the app does it (screening.grow_region from
one tap). Palm: tap at the image centre. Nail (left hand): taps picked by hand, one nail plate per photo. Eyelid: the
largest clearly pink, not-dark patch (eye_band). Overlays are written so every selection can be checked; selections listed in BAD_SELECTION are left out.
Labels: WHO cut-offs by age and sex (scripts.ingest_external.who_cutoff).
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

import cv2
import joblib
import numpy as np
import pandas as pd
from PIL import Image
from sklearn.metrics import roc_auc_score

import config
from netra import screening
from netra.masks import load_image
from scripts.ingest_external import who_cutoff

SITES = {"eye": ("left_eye", "right_eye"), "nail": ("left_nail",), "palm": ("palm_left", "palm_right")}
# nail: one clear nail plate per photo, picked by hand on a gridded contact sheet (fractions of width, height)
NAIL_TAPS = {1: (.45, .78), 2: (.50, .80), 3: (.45, .38), 4: (.40, .40), 5: (.58, .60), 6: (.60, .48), 7: (.40, .70),
             8: (.48, .56), 9: (.40, .72), 10: (.48, .60), 11: (.45, .55), 12: (.60, .55), 13: (.55, .62),
             14: (.82, .15), 15: (.45, .42), 16: (.68, .45), 17: (.22, .40), 18: (.72, .75), 19: (.35, .55),
             20: (.70, .68), 21: (.48, .58), 22: (.35, .42), 23: (.20, .25), 24: (.55, .35), 25: (.65, .16),
             26: (.65, .68)}
MAX_SIDE = 900
BAD_SELECTION = {"left_eye/15", "left_nail/7", "left_nail/11", "left_nail/13"}   # selection leaked off the tissue (overlay review)


def tap(rgb: np.ndarray, site: str) -> tuple[int, int]:
    h, w = rgb.shape[:2]
    lab = cv2.cvtColor(cv2.GaussianBlur(rgb, (31, 31), 0), cv2.COLOR_RGB2LAB).astype(float)
    L, a = lab[..., 0], lab[..., 1]
    if site == "palm":
        return w // 2, h // 2
    inner = np.zeros((h, w), bool); inner[h // 10: -h // 10, w // 10: -w // 10] = True
    score = a if site == "eye" else L + 0.5 * a
    score = np.where(inner, score, -np.inf)
    y, x = np.unravel_index(np.argmax(score), score.shape)
    return int(x), int(y)


def eye_band(rgb: np.ndarray) -> np.ndarray | None:
    """The everted lower eyelid: the largest connected patch that is both clearly pink (high CIELAB a*) and not dark
    (lashes, skin shadow). None when nothing plausible is found."""
    lab = cv2.cvtColor(cv2.GaussianBlur(rgb, (9, 9), 0), cv2.COLOR_RGB2LAB).astype(float)
    L, a = lab[..., 0], lab[..., 1]
    cand = (a > np.percentile(a, 85)) & (L > np.percentile(L, 35))
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
    cand = cv2.morphologyEx(cv2.morphologyEx(cand.astype(np.uint8), cv2.MORPH_OPEN, k), cv2.MORPH_CLOSE, k)
    n, lbl, stats, _ = cv2.connectedComponentsWithStats(cand)
    if n < 2:
        return None
    big = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    region = lbl == big
    return region if region.sum() >= config.MIN_PIXELS else None


def age_years(row) -> float:
    born = datetime.strptime(str(row["Date Of Birth"]), "%m/%d/%Y")
    taken = datetime.strptime(" ".join(str(row["Created On"]).split()[1:4]), "%b %d %Y")
    return (taken - born).days / 365.25


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("--overlays", type=Path)
    args = ap.parse_args()
    lab = pd.read_csv(args.folder / "DATASAMPLE.csv")
    lab["age"] = lab.apply(age_years, axis=1)
    lab["cutoff"] = [who_cutoff(a, s) for a, s in zip(lab["age"], lab["Gender"])]
    lab["label"] = (lab["Haemoglobin (gm/dL)"] < lab["cutoff"]).astype(int)
    rows = []
    for site, folders in SITES.items():
        bundle = joblib.load(config.OUT_DIR / "models" / f"screen_{site}.joblib")
        for folder in folders:
            for r in lab.itertuples():
                key = f"{folder}/{r[1]}"
                path = args.folder / folder / f"{r[1]}.jpeg"
                if not path.exists() or key in BAD_SELECTION:
                    continue
                rgb, _ = load_image(path)
                s = MAX_SIDE / max(rgb.shape[:2])
                if s < 1:
                    rgb = cv2.resize(rgb, (round(rgb.shape[1] * s), round(rgb.shape[0] * s)), interpolation=cv2.INTER_AREA)
                if site == "nail":
                    fx, fy = NAIL_TAPS[r[1]]
                    x, y = int(fx * rgb.shape[1]), int(fy * rgb.shape[0])
                    region = screening.grow_region(rgb, x, y)
                elif site == "eye" and (band := eye_band(rgb)) is not None:
                    region = band
                    ys, xs = np.nonzero(band); x, y = int(xs.mean()), int(ys.mean())
                else:
                    x, y = tap(rgb, site)
                    region = screening.grow_region(rgb, x, y)
                photo = screening.analyse_photo(rgb, region, site)
                if args.overlays:
                    ov = rgb.copy(); ov[region] = (0.5 * ov[region] + [0, 127, 0]).astype(np.uint8)
                    cv2.circle(ov, (x, y), 8, (255, 0, 0), -1)
                    args.overlays.mkdir(parents=True, exist_ok=True)
                    Image.fromarray(ov).save(args.overlays / f"{folder}_{r[1]}.jpg")
                if photo is None:
                    continue
                feats = screening.features(photo, bundle)
                p = screening.probability(bundle, feats)
                rows.append({**{f"f_{k}": v for k, v in feats.items()}, "site": site, "photo": key, "child": r[1], "hb": r[8], "label": r.label, "p": p,
                             "refer": int(p >= bundle["threshold"]),
                             "checks_ok": all(c["ok"] for c in photo.checks.values())})
    df = pd.DataFrame(rows)
    out = {}
    for site, d in df.groupby("site"):
        y, p, ref = d["label"].to_numpy(), d["p"].to_numpy(), d["refer"].to_numpy()
        out[site] = {"photos": int(len(d)), "children": int(d["child"].nunique()), "anaemic_photos": int(y.sum()),
                     "auc": float(roc_auc_score(y, p)) if 0 < y.sum() < len(y) else None,
                     "sensitivity": float(ref[y == 1].mean()) if y.sum() else None,
                     "specificity": float(1 - ref[y == 0].mean()) if (y == 0).sum() else None,
                     "spearman_p_vs_hb": float(pd.Series(p).corr(pd.Series(d["hb"].to_numpy()), method="spearman"))}
    print(json.dumps(out, indent=2))
    df.to_csv(config.OUT_DIR / "results" / "imagehb_external_predictions.csv", index=False)
    (config.OUT_DIR / "results" / "imagehb_external.json").write_text(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
