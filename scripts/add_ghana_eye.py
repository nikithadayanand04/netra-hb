"""Add the Ghana conjunctiva dataset (originals AND their rotated / copied versions) to the eye model's training data.

    python -m scripts.add_ghana_eye "<folder with the unzipped Ghana conjunctiva PNGs>"

Source: "Application of Machine Learning in Detecting Iron Deficiency Anemia Using Conjunctiva image Dataset from
Ghana", Mendeley Data, DOI 10.17632/nt7r8hv2pz.1, CC BY 4.0. Labels are the dataset's file-name labels
(Anemic / Non-anemic); there is no Hb value per image.

Nothing is thrown away for being a duplicate. Instead every image is placed in a cross-validation group so that copies
of one child can never be in the training and the test fold at the same time:
  * the dataset's own copies ("Anemic-001 (3).png", "... - Copy.png", FV/RA) join the group of their original;
  * originals that are re-crops of each other (netra.ghana duplicate clusters) share one group;
  * originals that are the same image as a CP-AnemiC photo join that CP-AnemiC photo's group (shared_group).
Only clusters whose members carry both labels (contradictory labels) and images with too little tissue are dropped.

Outputs (read automatically by scripts.train_robust):
  outputs/external/features_ghana_conjunctiva_eye.csv   originals: real rows, scored in cross-validation
  outputs/external/aug_ghana_conjunctiva_eye.csv        copies: training-only rows, never scored
  outputs/results/ghana_conjunctiva.json                counts
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

import config
from netra.ghana import group_and_clean, parse_name, scan

KEY = "ghana_conjunctiva"
COLS = list(config.CANDIDATE_FEATURES)
OUT = config.OUT_DIR / "external"
CP_MATCH_Z = 0.10   # standardised feature distance below which a Ghana original counts as a CP-AnemiC photo (exact copies are ~0; 0.10 is conservative: borderline re-crops are grouped too)


def cp_matches(orig: pd.DataFrame) -> tuple[pd.Series, np.ndarray]:
    """Nearest CP-AnemiC photo for each Ghana original, by colour features (same extraction pipeline)."""
    cp = pd.read_csv(config.FEATURES_CSV).dropna(subset=COLS)
    mu, sd = cp[COLS].mean(), cp[COLS].std() + 1e-9
    A, B = ((orig[COLS] - mu) / sd).to_numpy(float), ((cp[COLS] - mu) / sd).to_numpy(float)
    d = np.sqrt(((A[:, None, :] - B[None]) ** 2).mean(-1))
    j = d.argmin(axis=1)
    return pd.Series(cp["cv_group"].astype(str).to_numpy()[j], index=orig.index), d[np.arange(len(j)), j]


def main(folder: Path) -> None:
    files = sorted(p for p in folder.glob("*.png") if not p.name.startswith("._"))
    info = pd.DataFrame([{"path": p, **(parse_name(p.name) or {})} for p in files])
    skipped_names = int(info["num"].isna().sum())
    info = info.dropna(subset=["num"]).reset_index(drop=True)
    info["child"] = info["prefix"].str.lower() + "-" + info["num"].astype(int).astype(str)
    print(f"{len(files)} images: {int(info['original'].sum())} originals, {int((~info['original']).sum())} copies, "
          f"{skipped_names} unparsed names; measuring colour features ...", flush=True)
    feats = scan(list(info["path"]))
    df = pd.concat([info.drop(columns="path"), feats.drop(columns=["hashes"])], axis=1)
    df["hashes"] = feats["hashes"]

    orig = group_and_clean(df[df["original"]].reset_index(drop=True), KEY)
    cp_group, cp_dist = cp_matches(orig)
    orig["cp_distance"] = cp_dist
    orig["shared_group"] = np.where(cp_dist < CP_MATCH_Z, "cp_anemic:" + cp_group, "")
    # a cluster that touches CP-AnemiC joins that CP group as a whole
    first = orig[orig["shared_group"] != ""].groupby("cluster")["shared_group"].first()
    orig["shared_group"] = orig["cluster"].map(first).fillna("")

    child_group = orig.drop_duplicates("child").set_index("child")[["cv_group", "shared_group", "drop_reason", "label"]]
    copies = df[~df["original"]].reset_index(drop=True)
    copies = copies.join(child_group[["cv_group", "shared_group", "drop_reason"]], on="child")
    no_orig = copies["cv_group"].isna()
    copies.loc[no_orig, "cv_group"] = KEY + ":" + copies.loc[no_orig, "child"]
    copies[["shared_group", "drop_reason"]] = copies[["shared_group", "drop_reason"]].fillna("")
    copies.loc[copies["tissue_px"] < config.MIN_PIXELS, "drop_reason"] = "low_tissue"

    keep_o, keep_c = orig[orig["drop_reason"] == ""], copies[copies["drop_reason"] == ""]
    meta = ["file", "label", "cv_group", "shared_group"]
    OUT.mkdir(parents=True, exist_ok=True)
    real = keep_o[meta + COLS].assign(hb=np.nan, patient_id=lambda d: KEY + ":" + d["file"].str.removesuffix(".png"),
                                      dataset=KEY)
    real.to_csv(OUT / f"features_{KEY}_eye.csv", index=False)
    keep_c[meta + COLS].to_csv(OUT / f"aug_{KEY}_eye.csv", index=False)

    summary = {
        "source": "Mendeley Data, DOI 10.17632/nt7r8hv2pz.1, CC BY 4.0",
        "images_in_download": len(files), "originals": int(len(orig)), "copies": int(len(copies)),
        "originals_kept": int(len(keep_o)), "copies_kept": int(len(keep_c)),
        "anaemic_originals": int(keep_o["label"].sum()), "normal_originals": int((keep_o["label"] == 0).sum()),
        "originals_same_image_as_cp_anemic": int((keep_o["shared_group"] != "").sum()),
        "copies_without_original": int(no_orig.sum()),
        "dropped": pd.concat([orig, copies])["drop_reason"].value_counts().drop("", errors="ignore").to_dict(),
        "cv_groups": int(pd.Series(np.where(keep_o["shared_group"] != "", keep_o["shared_group"], keep_o["cv_group"]))
                         .nunique()),
        "cp_match_threshold_z": CP_MATCH_Z,
        "cp_distance_quantiles": {q: float(np.quantile(cp_dist, q)) for q in (0.05, 0.25, 0.5, 0.75, 0.95)},
    }
    (config.OUT_DIR / "results" / f"{KEY}.json").write_text(json.dumps(summary, indent=2, default=int))
    print(json.dumps(summary, indent=2, default=int))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
