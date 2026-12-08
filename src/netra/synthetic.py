"""Synthetic patients: new training rows made from the real photos' features when no more real photos are available.

Each synthetic patient is a point between a real patient and one of its 5 nearest real patients of the same class
(SMOTE-style), then seen through a mildly different simulated camera (netra.camera_aug) so it is not just an average
of two rows. Eye patients also get an interpolated Hb, which stays on the same side of 11 g/dL as both parents.

Synthetic rows are for training only: scripts.train_robust makes them from the training fold, never scores them, and
keeps every synthetic row out of any fold that holds one of its parents.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from netra.camera_aug import augment_row_features

K_NEIGHBOURS = 5
CAMERA_STRENGTH = 0.35


def make_patients(X: np.ndarray, y: np.ndarray, cols: list[str], n_new: int, rng: np.random.Generator,
                  hb: np.ndarray | None = None, normalise: str | None = None) -> pd.DataFrame:
    """n_new synthetic patients from real rows X (features in `cols` order), class balance kept as in y."""
    rows = []
    for cls in np.unique(y):
        idx = np.flatnonzero(y == cls)
        m = int(round(n_new * len(idx) / len(y)))
        if m == 0 or len(idx) < 2:
            continue
        Z = X[idx] / (X[idx].std(axis=0) + 1e-9)
        d = ((Z[:, None, :] - Z[None, :, :]) ** 2).sum(-1)
        np.fill_diagonal(d, np.inf)
        nn = np.argsort(d, axis=1)[:, :min(K_NEIGHBOURS, len(idx) - 1)]
        a = rng.integers(0, len(idx), m)
        b = nn[a, rng.integers(0, nn.shape[1], m)]
        lam = rng.uniform(0, 1, m)
        for ai, bi, l in zip(a, b, lam):
            pa, pb = idx[ai], idx[bi]
            x = X[pa] + l * (X[pb] - X[pa])
            x = augment_row_features(dict(zip(cols, x)), cols, rng, 1, strength=CAMERA_STRENGTH,
                                     normalise=normalise)[0]
            row = {**dict(zip(cols, x)), "label": int(cls), "parent_a": int(pa), "parent_b": int(pb)}
            if hb is not None:
                row["hb"] = float(hb[pa] + l * (hb[pb] - hb[pa])) if not np.isnan(hb[pa] + hb[pb]) else np.nan
            rows.append(row)
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- second generator: Gaussian mixture
GMM_MAX_COMPONENTS = 4
HB_CUTOFF = 11.0   # eye labels: anaemic when Hb < 11 g/dL (WHO); synthetic Hb stays on its class's side


def _order_percentiles(df: pd.DataFrame, cols: list[str]) -> None:
    """Keep p10 <= median <= p90 for every feature that has all three (a real photo always does)."""
    for c in {k.rsplit("_", 1)[0] for k in cols if k.endswith("_p10")}:
        trio = [f"{c}_p10", f"{c}_med", f"{c}_p90"]
        if all(t in df for t in trio):
            df[trio] = np.sort(df[trio].to_numpy(float), axis=1)


def make_patients_gmm(X: np.ndarray, y: np.ndarray, cols: list[str], n_new: int, rng: np.random.Generator,
                      hb: np.ndarray | None = None, normalise: str | None = None) -> pd.DataFrame:
    """n_new synthetic patients drawn from a Gaussian mixture fitted to each class of the real rows.

    Unlike the SMOTE-style patients (always on a line between two real patients), these come from the whole shape of
    each class, so they fill gaps between clusters. Each is then seen through a mildly different simulated camera.
    parent_a / parent_b hold the nearest real patient of the same class, for traceability and fold bookkeeping."""
    from sklearn.mixture import GaussianMixture

    use_hb = hb is not None and not np.isnan(hb).any()
    rows = []
    for cls in np.unique(y):
        idx = np.flatnonzero(y == cls)
        m = int(round(n_new * len(idx) / len(y)))
        if m == 0 or len(idx) < 10:
            continue
        D = np.column_stack([X[idx], hb[idx]]) if use_hb else X[idx]
        mu, sd = D.mean(axis=0), D.std(axis=0) + 1e-9
        Z = (D - mu) / sd
        k = int(np.clip(len(idx) // 60, 1, GMM_MAX_COMPONENTS))
        gm = GaussianMixture(k, covariance_type="full", reg_covar=0.05,
                             random_state=int(rng.integers(1 << 31))).fit(Z)
        S = gm.sample(m)[0] * sd + mu
        S = S[rng.permutation(m)]
        nearest = ((((S - mu) / sd)[:, None, :] - Z[None, :, :]) ** 2).sum(-1).argmin(axis=1)
        feats = pd.DataFrame(S[:, :len(cols)], columns=cols)
        _order_percentiles(feats, cols)
        for i, r in enumerate(feats.to_dict("records")):
            x = augment_row_features(r, cols, rng, 1, strength=CAMERA_STRENGTH, normalise=normalise)[0]
            pa = int(idx[nearest[i]])
            row = {**dict(zip(cols, x)), "label": int(cls), "parent_a": pa, "parent_b": pa, "generator": "gmm"}
            if hb is not None:
                h = float(S[i, -1]) if use_hb else np.nan
                if use_hb:
                    h = min(h, HB_CUTOFF - 0.05) if cls == 1 else max(h, HB_CUTOFF)
                row["hb"] = h
            rows.append(row)
    return pd.DataFrame(rows)


def make_mixed(X, y, cols, n_new, rng, hb=None, normalise=None, gmm_share: float = 0.5) -> pd.DataFrame:
    """Half SMOTE-style patients, half Gaussian-mixture patients (by default)."""
    n_gmm = int(round(n_new * gmm_share))
    a = make_patients(X, y, cols, n_new - n_gmm, rng, hb=hb, normalise=normalise).assign(generator="smote")
    b = make_patients_gmm(X, y, cols, n_gmm, rng, hb=hb, normalise=normalise)
    return pd.concat([a, b], ignore_index=True)


GENERATORS = {"smote": make_patients, "gmm": make_patients_gmm, "mix": make_mixed}
