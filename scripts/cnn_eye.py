"""CNN transfer learning for the eye (conjunctiva) screen: MobileNetV2 features + a small classifier, compared with
the colour-feature model on the same photos, folds and tests.

    python -m scripts.cnn_eye --ghana "<Ghana conjunctiva PNG folder>" --imagehb "<ImageHB sample folder>"
                              --model <mobilenetv2_features.onnx> [--pylib <dir with onnxruntime>]

CNN: MobileNetV2 (ONNX Model Zoo, mobilenetv2-12, pretrained on ImageNet), used as a fixed feature extractor: each
photo becomes the 1,280 numbers of its last pooling layer. Every photo is shown to it the same way: the tissue only,
background black, cropped to the tissue, padded to a square, 224 x 224, ImageNet normalisation.

Data: Ghana conjunctiva originals (real rows, scored) and the dataset's rotated copies (training only), grouped by
child exactly as in scripts.add_ghana_eye. CP-AnemiC raw photos are not on this machine, so this comparison uses the
Ghana photos only, for both models.
Camera robustness: every training photo is also shown through K_TRAIN simulated cameras (netra.camera_aug), and every
test photo through M_TEST other simulated cameras ("camera-shifted" scores), as for the colour model.
External test: the ImageHB sample (26 Indian children, measured Hb), eyelid selected with eye_band.

Writes outputs/results/cnn_eye.json.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image
from sklearn.decomposition import PCA
from sklearn.ensemble import ExtraTreesClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC

import config
from netra.camera_aug import camera_transform, sample_camera
from netra.masks import load_image, make_mask
from netra.robust import expand

COLS = list(config.CANDIDATE_FEATURES)
K_TRAIN, M_TEST, SEEDS = 4, 3, (1, 2, 3)
MEAN, STD = np.array([0.485, 0.456, 0.406]), np.array([0.229, 0.224, 0.225])


class Embedder:
    def __init__(self, model: Path):
        import onnxruntime as ort
        self.s = ort.InferenceSession(str(model), providers=["CPUExecutionProvider"])
        self.inp, self.out = self.s.get_inputs()[0].name, self.s.get_outputs()[-1].name

    def __call__(self, crops: list[np.ndarray]) -> np.ndarray:
        out = []
        for i in range(0, len(crops), 32):
            x = (np.stack(crops[i:i + 32]).astype(np.float32) / 255.0 - MEAN) / STD
            out.append(self.s.run([self.out], {self.inp: x.transpose(0, 3, 1, 2).astype(np.float32)})[0]
                       .reshape(len(x), -1))
        return np.vstack(out)


def to_crop(rgb: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """Tissue on black, cropped to its bounding box, padded square, 224 x 224."""
    ys, xs = np.nonzero(mask)
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    img = np.where(mask[..., None], rgb, 0)[y0:y1, x0:x1].astype(np.uint8)
    h, w = img.shape[:2]
    side = max(h, w)
    sq = np.zeros((side, side, 3), np.uint8)
    sq[(side - h) // 2:(side - h) // 2 + h, (side - w) // 2:(side - w) // 2 + w] = img
    return np.asarray(Image.fromarray(sq).resize((224, 224), Image.BILINEAR))


def camera_view(rgb: np.ndarray, mask: np.ndarray, rng) -> np.ndarray:
    out = rgb.copy()
    out[mask] = np.clip(camera_transform(rgb[mask], sample_camera(rng), rng), 0, 255)
    return out


def ghana_photo(path: Path):
    rgb, alpha = load_image(path)
    m = make_mask(rgb, alpha)
    return rgb, m.tissue


def embed_set(emb, items, k, seed):
    """items: list of (rgb, mask). Returns clean embeddings (n, d) and camera views (n, k, d)."""
    rng = np.random.default_rng(seed)
    clean = emb([to_crop(r, m) for r, m in items])
    views = emb([to_crop(camera_view(r, m, rng), m) for r, m in items for _ in range(k)]) if k else None
    return clean, (views.reshape(len(items), k, -1) if k else None)


def models():
    return {
        "cnn_logreg": lambda: make_pipeline(StandardScaler(), PCA(64, random_state=0),
                                            LogisticRegression(C=0.05, class_weight="balanced", max_iter=5000)),
        "cnn_svm": lambda: make_pipeline(StandardScaler(), PCA(64, random_state=0),
                                         SVC(C=1.0, probability=True, class_weight="balanced", random_state=0)),
        "cnn_extratrees": lambda: make_pipeline(StandardScaler(), PCA(64, random_state=0),
                                                ExtraTreesClassifier(500, min_samples_leaf=5, class_weight="balanced",
                                                                     n_jobs=-1, random_state=0)),
    }


def colour_model():
    return make_pipeline(StandardScaler(), LogisticRegression(C=0.3, class_weight="balanced", max_iter=5000)), \
        RandomForestClassifier(400, min_samples_leaf=8, class_weight="balanced", n_jobs=-1, random_state=0)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ghana", type=Path, required=True)
    ap.add_argument("--imagehb", type=Path, required=True)
    ap.add_argument("--model", type=Path, required=True)
    ap.add_argument("--pylib", type=Path)
    a = ap.parse_args()
    if a.pylib:
        sys.path.append(str(a.pylib))
    t0 = time.time()
    emb = Embedder(a.model)
    ext = config.OUT_DIR / "external"
    real = pd.read_csv(ext / "features_ghana_conjunctiva_eye.csv")
    aug = pd.read_csv(ext / "aug_ghana_conjunctiva_eye.csv")
    y, g = real["label"].to_numpy(), real["cv_group"].astype(str).to_numpy()
    print(f"embedding {len(real)} originals x (1 + {K_TRAIN} + {M_TEST} cameras) and {len(aug)} copies ...", flush=True)
    items = [ghana_photo(a.ghana / f) for f in real["file"]]
    E_clean, E_trainviews = embed_set(emb, items, K_TRAIN, 0)
    _, E_testviews = embed_set(emb, items, M_TEST, 1000)
    E_aug, _ = embed_set(emb, [ghana_photo(a.ghana / f) for f in aug["file"]], 0, 0)
    aug_group = aug["cv_group"].astype(str).to_numpy()
    print(f"  done ({time.time() - t0:.0f}s)", flush=True)

    # ImageHB external photos (eyelid selected the same way as scripts.imagehb_external_test)
    from scripts.imagehb_external_test import BAD_SELECTION, eye_band, age_years
    from scripts.ingest_external import who_cutoff
    import cv2
    lab = pd.read_csv(a.imagehb / "DATASAMPLE.csv")
    lab["age"] = lab.apply(age_years, axis=1)
    lab["label"] = [int(h < who_cutoff(ag, s)) for h, ag, s in zip(lab["Haemoglobin (gm/dL)"], lab["age"], lab["Gender"])]
    hb_items, hb_child, hb_y = [], [], []
    for folder in ("left_eye", "right_eye"):
        for r in lab.itertuples():
            if f"{folder}/{r[1]}" in BAD_SELECTION:
                continue
            rgb, _ = load_image(a.imagehb / folder / f"{r[1]}.jpeg")
            s = 900 / max(rgb.shape[:2])
            if s < 1:
                rgb = cv2.resize(rgb, (round(rgb.shape[1] * s), round(rgb.shape[0] * s)), interpolation=cv2.INTER_AREA)
            band = eye_band(rgb)
            if band is None:
                continue
            hb_items.append((rgb, band)); hb_child.append(r[1]); hb_y.append(r.label)
    E_hb, _ = embed_set(emb, hb_items, 0, 0)
    hb_child, hb_y = np.array(hb_child), np.array(hb_y)

    # colour features of the same photos (for the colour baseline)
    from netra.features import image_features
    C_clean = real[COLS].to_numpy(float)
    C_aug = aug[COLS].to_numpy(float)
    def colour_of(items_):
        return np.array([[image_features(r, m, 0.0)[c] for c in COLS] for r, m in items_])
    C_hb = colour_of(hb_items)
    rng = np.random.default_rng(1000)
    C_testviews = np.stack([colour_of([(camera_view(r, m, rng), m) for _ in range(M_TEST)]) for r, m in items])
    rng = np.random.default_rng(0)
    C_trainviews = np.stack([colour_of([(camera_view(r, m, rng), m) for _ in range(K_TRAIN)]) for r, m in items])

    def per_child_auc(p):
        d = pd.DataFrame({"c": hb_child, "p": p, "y": hb_y}).groupby("c").mean()
        return float(roc_auc_score(d["y"], d["p"]))

    def evaluate(name, fit_predict, Xc, Xtrv, Xtev, Xaug, Xhb):
        res = {"clean": [], "camera_shifted": []}
        for seed in SEEDS:
            oof_c, oof_s = np.zeros(len(y)), np.zeros((len(y), M_TEST))
            for tr, te in StratifiedGroupKFold(5, shuffle=True, random_state=seed).split(Xc, y, g):
                keep = np.isin(aug_group, g[tr])
                Xtr = np.vstack([Xc[tr], Xtrv[tr].reshape(-1, Xc.shape[1]), Xaug[keep]])
                ytr = np.concatenate([y[tr], np.repeat(y[tr], K_TRAIN), aug["label"].to_numpy()[keep]])
                oof_c[te], s = fit_predict(Xtr, ytr, [Xc[te], Xtev[te].reshape(-1, Xc.shape[1])])
                oof_s[te] = s.reshape(len(te), -1)
            res["clean"].append(roc_auc_score(y, oof_c))
            res["camera_shifted"].append(roc_auc_score(np.repeat(y, M_TEST), oof_s.ravel()))
        Xall = np.vstack([Xc, Xtrv.reshape(-1, Xc.shape[1]), Xaug])
        yall = np.concatenate([y, np.repeat(y, K_TRAIN), aug["label"].to_numpy()])
        (p_hb,) = fit_predict(Xall, yall, [Xhb])
        out = {"clean_auc": float(np.mean(res["clean"])), "camera_shifted_auc": float(np.mean(res["camera_shifted"])),
               "clean_auc_by_seed": [float(v) for v in res["clean"]],
               "camera_shifted_auc_by_seed": [float(v) for v in res["camera_shifted"]],
               "imagehb_auc": per_child_auc(p_hb)}
        print(f"{name:16s} clean AUC {out['clean_auc']:.3f} | camera-shifted AUC {out['camera_shifted_auc']:.3f} | "
              f"ImageHB AUC {out['imagehb_auc']:.3f}", flush=True)
        return out

    def fp(make):
        def f(X, yy, tests):
            m = make().fit(X, yy)
            return [m.predict_proba(t)[:, 1] for t in tests]
        return f

    def fp_colour(X, yy, tests):
        lr, rf = colour_model()
        Xe = expand(X, COLS)
        lr.fit(Xe, yy); rf.fit(Xe, yy)
        return [(lr.predict_proba(expand(t, COLS))[:, 1] + rf.predict_proba(expand(t, COLS))[:, 1]) / 2 for t in tests]

    report = {"photos": int(len(real)), "copies": int(len(aug)), "imagehb_photos": int(len(hb_items)),
              "cnn": "MobileNetV2 (ONNX Model Zoo mobilenetv2-12, ImageNet), 1,280-d pooled features"}
    report["colour_features"] = evaluate("colour_features", fp_colour, C_clean, C_trainviews, C_testviews, C_aug, C_hb)
    for name, make in models().items():
        report[name] = evaluate(name, fp(make), E_clean, E_trainviews, E_testviews, E_aug, E_hb)
    both = lambda E, C: np.concatenate([E, expand(C.reshape(-1, len(COLS)), COLS).reshape(*C.shape[:-1], -1)], axis=-1)
    report["cnn_plus_colour_logreg"] = evaluate(
        "cnn+colour", fp(models()["cnn_logreg"]), both(E_clean, C_clean), both(E_trainviews, C_trainviews),
        both(E_testviews, C_testviews), both(E_aug, C_aug), both(E_hb, C_hb))
    (config.OUT_DIR / "results" / "cnn_eye.json").write_text(json.dumps(report, indent=2))
    print(f"total {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
