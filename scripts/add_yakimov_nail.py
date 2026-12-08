"""Add the Yakimov et al. (2024) fingernail dataset (measured venous Hb) to the nail model's training data.

    python -m scripts.add_yakimov_nail "<unzipped data.zip folder with metadata.csv and photo/>"

Source: Yakimov B. et al., "Dataset of human skin and fingernails images for non-invasive haemoglobin level
assessment", Scientific Data 11:1070 (2024), figshare DOI 10.6084/m9.figshare.c.6760179, licence CC0.
250 adults (18-95 years, Russia), one photo per patient with three marked nail plates.

One row per patient: the colour features of the three nail plates together, measured with the same tissue mask and
feature code as the Ghana nail photos (netra.masks.make_mask + netra.features.image_features, per nail crop).
Label: anaemic when Hb < 12 g/dL. The dataset holds no sex or age, so the WHO cut-off for non-pregnant women (12) is
used for everyone; men below 13 g/dL are therefore labelled not anaemic (stated in the docs).
Bounding boxes in metadata.csv are [row1, col1, row2, col2].

Output: outputs/external/features_yakimov_nail_nail.csv (read automatically by scripts.train_robust),
        outputs/results/yakimov_nail.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

import config
from netra.features import image_features
from netra.masks import load_image, make_mask

KEY = "yakimov_nail"
HB_CUTOFF = 12.0
COLS = list(config.CANDIDATE_FEATURES)


def patient_features(rgb: np.ndarray, boxes: list[list[int]]) -> dict | None:
    full = np.zeros(rgb.shape[:2], bool)
    glare_px = tissue_px = 0
    for r1, c1, r2, c2 in boxes:
        r1, c1 = max(r1, 0), max(c1, 0)
        crop = rgb[r1:r2, c1:c2]
        if crop.size == 0:
            continue
        m = make_mask(crop)
        full[r1:r2, c1:c2] |= m.mask
        tissue_px += int(m.tissue.sum())
        glare_px += int(round(m.glare_frac * m.tissue.sum()))
    if full.sum() < config.MIN_PIXELS:
        return None
    return image_features(rgb, full, glare_px / max(tissue_px, 1))


def main(folder: Path) -> None:
    meta = pd.read_csv(folder / "metadata.csv")
    rows, skipped = [], {"no_photo": 0, "too_little_nail": 0}
    for r in meta.itertuples():
        path = folder / "photo" / f"{r.PATIENT_ID}.jpg"
        if not path.exists():
            skipped["no_photo"] += 1
            continue
        rgb, _ = load_image(path)
        f = patient_features(rgb, json.loads(r.NAIL_BOUNDING_BOXES))
        if f is None:
            skipped["too_little_nail"] += 1
            continue
        hb = r.HB_LEVEL_GperL / 10.0
        rows.append({**f, "patient_id": f"{KEY}:{r.PATIENT_ID}", "cv_group": str(r.PATIENT_ID), "hb": hb,
                     "label": int(hb < HB_CUTOFF), "dataset": KEY})
    df = pd.DataFrame(rows)
    out = config.OUT_DIR / "external"
    out.mkdir(parents=True, exist_ok=True)
    df.to_csv(out / f"features_{KEY}_nail.csv", index=False)
    summary = {"source": "Yakimov et al., Sci Data 11:1070 (2024); figshare DOI 10.6084/m9.figshare.c.6760179; CC0",
               "patients_in_download": int(len(meta)), "patients_kept": int(len(df)),
               "anaemic": int(df["label"].sum()), "not_anaemic": int((df["label"] == 0).sum()),
               "hb_cutoff_g_dl": HB_CUTOFF, "hb_g_dl": df["hb"].describe().round(2).to_dict(), "skipped": skipped}
    (config.OUT_DIR / "results" / f"{KEY}.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
