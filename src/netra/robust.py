"""The camera-robust screening model saved in the app bundles (scikit-learn only, no imblearn needed to load it)."""
from __future__ import annotations

import numpy as np
from sklearn.base import BaseEstimator, ClassifierMixin
from sklearn.ensemble import ExtraTreesClassifier, HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.neighbors import KNeighborsClassifier
from sklearn.svm import SVC
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

PROBA_CLIP = 1e-3

# Column positions in config.CANDIDATE_FEATURES (the 23 app inputs); spreads (p90 - p10) are unchanged by a camera's
# colour gains, so they carry the redness signal through white-balance and exposure differences.
_SPREADS = (("chrom_r_p90", "chrom_r_p10"), ("lab_a_p90", "lab_a_p10"), ("a_over_L_p90", "a_over_L_p10"),
            ("erythema_index_p90", "erythema_index_p10"), ("hsv_s_p90", "hsv_s_p10"))


def expand(X: np.ndarray, columns: list[str] | None) -> np.ndarray:
    """23 colour features + 5 spreads + 3 within-photo contrasts (median vs low tail)."""
    if not columns:
        return X
    i = {c: k for k, c in enumerate(columns)}
    extra = [X[:, i[a]] - X[:, i[b]] for a, b in _SPREADS]
    extra += [X[:, i["erythema_index_med"]] - X[:, i["erythema_index_p10"]],
              X[:, i["a_over_L_med"]] - X[:, i["a_over_L_p10"]],
              X[:, i["chrom_r_med"]] - X[:, i["chrom_r_p10"]]]
    return np.column_stack([X, *extra])


def _logit(p: np.ndarray) -> np.ndarray:
    p = np.clip(np.asarray(p, float), PROBA_CLIP, 1 - PROBA_CLIP)
    return np.log(p / (1 - p)).reshape(-1, 1)


def members(seed: int = 42) -> dict:
    return {
        "hist_gb": HistGradientBoostingClassifier(max_iter=300, learning_rate=0.05, max_leaf_nodes=15,
                                                  min_samples_leaf=40, l2_regularization=1.0,
                                                  class_weight="balanced", random_state=seed),
        "extra_trees": ExtraTreesClassifier(n_estimators=300, min_samples_leaf=8, max_features=0.5,
                                            class_weight="balanced", n_jobs=-1, random_state=seed),
        "random_forest": RandomForestClassifier(n_estimators=300, min_samples_leaf=8, max_features="sqrt",
                                                class_weight="balanced", n_jobs=-1, random_state=seed),
        "logreg": make_pipeline(StandardScaler(), LogisticRegression(C=0.3, class_weight="balanced", max_iter=2000)),
        # added Dec 2026: smooth (SVM) and local (KNN) decision shapes complement the trees; small but consistent gain
        # on camera-shifted real held-out photos at all three sites (see docs/data_expansion_update.md)
        "svm": make_pipeline(StandardScaler(), SVC(C=1.0, gamma="scale", probability=True, class_weight="balanced",
                                                   random_state=seed)),
        "knn": make_pipeline(StandardScaler(), KNeighborsClassifier(25, weights="distance")),
    }

DEFAULT_MEMBERS = ("hist_gb", "extra_trees", "random_forest", "logreg", "svm", "knn")
_PIPELINE_WEIGHTED = {"logreg": "logisticregression", "svm": "svc"}   # pipeline members that accept sample weights
_UNWEIGHTED = {"knn"}                                                  # KNN has no sample weights


class RobustScreen(ClassifierMixin, BaseEstimator):
    """Soft vote of six model families trained on real + camera-shifted synthetic rows, then Platt-calibrated on
    grouped out-of-fold probabilities of the real rows. `threshold_` and `calibrator_` are set by the training script
    (scripts.train_robust), which owns the cross-validation."""

    def __init__(self, seed: int = 42, names: tuple = DEFAULT_MEMBERS,
                 columns: tuple | None = None):
        self.seed = seed
        self.names = names
        self.columns = columns

    def fit(self, X, y, sample_weight=None):
        X, y = expand(np.asarray(X, float), self.columns), np.asarray(y)
        all_members = members(self.seed)
        self.models_ = {}
        for n in self.names:
            m = all_members[n]
            if sample_weight is None or n in _UNWEIGHTED:
                m.fit(X, y)
            elif n in _PIPELINE_WEIGHTED:
                m.fit(X, y, **{f"{_PIPELINE_WEIGHTED[n]}__sample_weight": sample_weight})
            else:
                m.fit(X, y, sample_weight=sample_weight)
            self.models_[n] = m
        self.classes_ = np.array([0, 1])
        self.calibrator_ = None
        self.threshold_ = 0.5
        return self

    def raw_proba(self, X) -> np.ndarray:
        X = expand(np.asarray(X, float), self.columns)
        return np.mean([m.predict_proba(X)[:, 1] for m in self.models_.values()], axis=0)

    def set_calibration(self, raw_oof: np.ndarray, y: np.ndarray) -> np.ndarray:
        self.calibrator_ = LogisticRegression(C=1e6).fit(_logit(raw_oof), y)
        return self.calibrator_.predict_proba(_logit(raw_oof))[:, 1]

    def calibrate(self, raw: np.ndarray) -> np.ndarray:
        return raw if self.calibrator_ is None else self.calibrator_.predict_proba(_logit(raw))[:, 1]

    def predict_proba(self, X):
        p = self.calibrate(self.raw_proba(X))
        return np.column_stack([1 - p, p])

    def predict(self, X):
        return (self.predict_proba(X)[:, 1] >= self.threshold_).astype(int)

    @property
    def members_(self) -> list[str]:
        return list(self.names)
