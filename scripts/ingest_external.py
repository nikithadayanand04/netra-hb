"""Turn the extra public datasets into training rows for scripts.train_robust.

1. Download each dataset from its link below (most need a free account or a click-through licence) and unpack it to
   data/external/<key>/   e.g. data/external/eyes_defy_anemia/...
2. python -m scripts.ingest_external            (or --only eyes_defy_anemia ghana_conjunctiva)
3. python -m scripts.train_robust

For every photo it finds: site (eye / palm / nail) from the registry or from folder and file names, label from an Hb
value in a metadata sheet (WHO cut-offs by age and sex) or else from folder / file names (anaemic vs non-anaemic),
tissue from a transparent or black background (otherwise the central oval of the photo), the same quality checks as
the app, the 23 colour features, and AUG_PER_IMAGE camera-shifted synthetic copies measured on the real pixels.
Output: outputs/external/features_<key>_<site>.csv (real rows) and aug_<key>_<site>.csv (synthetic rows).

Blood-count tables (CBC) are not photos: they go to scripts.train_cbc. Blood-smear microscopy (AneRBC) and the
NFHS-5 survey cannot train a camera-photo model and are listed only so it is clear why they are skipped here.
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

import numpy as np
import pandas as pd

import config
from netra import screening
from netra.camera_aug import augment_image_features
from netra.masks import load_image

EXT_DATA = config.ROOT / "data" / "external"
OUT = config.OUT_DIR / "external"
COLS = list(config.CANDIDATE_FEATURES)
AUG_PER_IMAGE = 12
MAX_LONG_SIDE = 900

# key: (kind, sites or None = detect from names, link)
REGISTRY = {
    # ---- photos used by the Screen models
    "eyes_defy_anemia":   ("image", ["eye"], "https://doi.org/10.21227/t5s2-4j73"),
    "girija_faridabad":   ("image", None, "https://doi.org/10.21227/n7km-nr64"),           # conjunctiva, palm, nail
    "ghana_conjunctiva":  ("image", ["eye"], "https://doi.org/10.17632/nt7r8hv2pz.1"),
    "imagehb":            ("image", None, "https://bdtd.github.io/ImageHB"),
    "emoglobin":          ("image", None, "https://doi.org/10.5281/zenodo.8277462"),
    "yakimov_skin_nail":  ("image", ["nail"], "https://doi.org/10.1038/s41597-024-03895-9"),
    "peru_multimodal":    ("image", None, "https://doi.org/10.51252/rcsi.v5i2.955"),
    "pediatric_palm":     ("image", ["palm"], "https://www.medrxiv.org/content/10.64898/2026.01.27.26344955"),
    "cp_anemic_extra":    ("image", ["eye"], "https://doi.org/10.17632/m53vz6b7fx"),       # only if not already in data/cp_anemic
    "ghana_palm_extra":   ("image", ["palm"], "https://doi.org/10.17632/ccr8cm22vz.1"),
    "ghana_nail_extra":   ("image", ["nail"], "https://doi.org/10.17632/2xx4j3kjg2.1"),
    # ---- blood counts: scripts.train_cbc
    "lucknow_cbc":        ("cbc", None, "https://doi.org/10.17632/dy9mfjchm7.1"),
    "noakhali_cbc":       ("cbc", None, "https://doi.org/10.17632/rnfzzy4wz6.1"),
    "chattogram_cbc":     ("cbc", None, "https://doi.org/10.17632/tnswkb4bt8.1"),
    "yemen_cbc_ferritin": ("cbc", None, "https://doi.org/10.17632/dmktk7t677.1"),
    "iraq_cbc":           ("cbc", None, "https://doi.org/10.17632/28s2bhdjfd.1"),
    "nhanes_cbc":         ("cbc", None, "https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2021/DataFiles/CBC_L.htm"),
    # ---- not usable for a camera-photo model
    "nfhs5_india":        ("survey", None, "https://dhsprogram.com/data/dataset/India_Standard-DHS_2020.cfm"),
    "anerbc":             ("smear", None, "https://doi.org/10.1093/database/baae120"),
}

SITE_WORDS = {"eye": ("conjunctiv", "eye", "palpebr", "eyelid", "forniceal"),
              "palm": ("palm",), "nail": ("nail", "finger")}
NEG = re.compile(r"non[\s_\-]?an(a)?emi|not[\s_\-]?an(a)?emi|normal|healthy|negative|control", re.I)
POS = re.compile(r"an(a)?emi|positive|iron[\s_\-]?defic|ida\b", re.I)
HB_NAMES = ("hb", "hgb", "haemoglobin", "hemoglobin", "hb_g_dl", "hb (g/dl)", "hgb_g_dl")


def site_of(path: Path, allowed: list[str] | None) -> str | None:
    text = str(path).lower()
    found = [s for s, words in SITE_WORDS.items() if any(w in text for w in words)]
    if allowed and len(allowed) == 1:
        return allowed[0]
    cands = [s for s in found if not allowed or s in allowed]
    return cands[0] if len(cands) == 1 else None


def folder_label(path: Path) -> int | None:
    text = "/".join(path.parts[-4:])
    if NEG.search(text):
        return 0
    if POS.search(text):
        return 1
    return None


CHILD_SETS = {"pediatric_palm", "cp_anemic_extra", "ghana_conjunctiva", "ghana_palm_extra", "ghana_nail_extra"}


def who_cutoff(age_years: float | None, sex: str | None, default: float = 12.0) -> float:
    """WHO Hb cut-off (g/dL). Unknown age: the dataset's default (11.0 for under-5 sets, else 12.0)."""
    if age_years is None or np.isnan(age_years):
        return default
    if age_years < 5:
        return 11.0
    if age_years < 12:
        return 11.5
    if age_years < 15:
        return 12.0
    return 13.0 if str(sex).strip().lower()[:1] == "m" else 12.0


def metadata_table(root: Path) -> dict[str, dict]:
    """file stem -> {"hb", "age", "sex"} from any csv/xlsx under the dataset folder that has an Hb column."""
    out = {}
    for f in list(root.rglob("*.csv")) + list(root.rglob("*.xlsx")) + list(root.rglob("*.xls")):
        try:
            sheets = pd.read_excel(f, sheet_name=None) if f.suffix != ".csv" else {"": pd.read_csv(f)}
        except Exception as e:   # unreadable sheet: skip it, say so
            print(f"  skip {f.name}: {e}")
            continue
        for df in sheets.values():
            low = {c: str(c).strip().lower() for c in df.columns}
            hb = next((c for c, l in low.items() if l in HB_NAMES or l.startswith("hb") or "haemoglobin" in l
                       or "hemoglobin" in l), None)
            idc = next((c for c, l in low.items() if any(k in l for k in ("image", "file", "id", "name"))), None)
            if hb is None or idc is None:
                continue
            age = next((c for c, l in low.items() if "age" in l), None)
            sex = next((c for c, l in low.items() if l in ("sex", "gender")), None)
            for _, r in df.iterrows():
                stem = Path(str(r[idc])).stem.strip()
                try:
                    v = float(str(r[hb]).replace(",", "."))
                except ValueError:
                    continue
                a = pd.to_numeric(r[age], errors="coerce") if age else None
                out[stem.lower()] = {"hb": v, "age": None if a is None else float(a), "sex": r[sex] if sex else None}
    return out


def tissue_for(rgb: np.ndarray, alpha) -> np.ndarray:
    t = screening.auto_tissue(rgb, alpha)
    if t is not None:
        return t
    h, w = rgb.shape[:2]
    return screening.oval_region(rgb.shape, int(w * 0.2), int(h * 0.2), int(w * 0.8), int(h * 0.8))


def ingest(key: str, rng: np.random.Generator) -> dict:
    kind, sites, link = REGISTRY[key]
    root = EXT_DATA / key
    if kind != "image":
        return {"key": key, "status": f"{kind}: not a photo set" + (" (use scripts.train_cbc)" if kind == "cbc" else "")}
    if not root.exists():
        return {"key": key, "status": f"missing: download {link} and unpack to {root.relative_to(config.ROOT)}"}
    meta = metadata_table(root)
    real, aug, skipped = {}, {}, {"no_label": 0, "no_site": 0, "bad_photo": 0, "mask_file": 0}
    files = [p for p in root.rglob("*") if p.suffix.lower() in config.IMAGE_EXTS]
    for path in files:
        if re.search(r"mask|label|annot|_gt\b", path.stem, re.I):
            skipped["mask_file"] += 1
            continue
        site = site_of(path, sites)
        if site is None:
            skipped["no_site"] += 1
            continue
        m = meta.get(path.stem.lower())
        if m:
            hb, cut = m["hb"], who_cutoff(m["age"], m["sex"], 11.0 if key in CHILD_SETS else 12.0)
            label = int(hb < cut)
        else:
            hb, label = np.nan, folder_label(path)
        if label is None:
            skipped["no_label"] += 1
            continue
        try:
            rgb, alpha = load_image(path)
        except Exception:
            skipped["bad_photo"] += 1
            continue
        scale = MAX_LONG_SIDE / max(rgb.shape[:2])
        if scale < 1:
            import cv2
            size = (round(rgb.shape[1] * scale), round(rgb.shape[0] * scale))
            rgb = cv2.resize(rgb, size, interpolation=cv2.INTER_AREA)
            alpha = None if alpha is None else cv2.resize(alpha, size, interpolation=cv2.INTER_NEAREST)
        photo = screening.analyse_photo(rgb, tissue_for(rgb, alpha), site)
        if photo is None or not photo.checks["light"]["ok"] or not photo.checks["glare"]["ok"]:
            skipped["bad_photo"] += 1
            continue
        group = path.stem
        f = screening.features(photo)
        real.setdefault(site, []).append({**f, "patient_id": f"{key}:{path.stem}", "cv_group": group,
                                          "hb": hb, "label": label, "dataset": key})
        for x in augment_image_features(photo.rgb, photo.mask, COLS, rng, AUG_PER_IMAGE):
            aug.setdefault(site, []).append({**dict(zip(COLS, x)), "cv_group": group, "label": label})
    OUT.mkdir(parents=True, exist_ok=True)
    counts = {}
    for site, rows in real.items():
        df = pd.DataFrame(rows)
        df.to_csv(OUT / f"features_{key}_{site}.csv", index=False)
        pd.DataFrame(aug[site]).to_csv(OUT / f"aug_{key}_{site}.csv", index=False)
        counts[site] = {"real": len(df), "anaemic": int(df.label.sum()), "synthetic": len(aug[site])}
    return {"key": key, "status": "ok" if counts else "no usable photos", "counts": counts, "skipped": skipped,
            "photos_found": len(files)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="+", choices=list(REGISTRY))
    args = ap.parse_args()
    rng = np.random.default_rng(config.SEED)
    for key in args.only or REGISTRY:
        r = ingest(key, rng)
        print(f"{key:20s} {r['status']}" + (f"  {r['counts']}  skipped {r['skipped']}" if r.get("counts") else ""))


if __name__ == "__main__":
    main()
