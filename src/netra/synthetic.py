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
