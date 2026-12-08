"""Camera-shift synthetic data.

Why: the training photos (CP-AnemiC eyelids, Ghana palms and nails) were taken with one kind of device and lighting.
A phone photo of a healthy eyelid is usually darker and warmer, so its raw colour features look "pale" to a model
trained only on those photos, and the result comes out Refer (anaemic) when it should be Normal.

What this module does:
1. `camera_transform` simulates a different camera on real pixels: exposure, white balance, tone curve (gamma),
   saturation, sensor noise and 8-bit rounding, done in linear light the way a camera pipeline works.
2. `augment_image_features` applies it to a real photo's tissue pixels and recomputes the 23 colour features
   (used when the raw images are present in data/).
3. `augment_row_features` is for training rows whose images are not available (only their features are): it builds a
   proxy pixel cloud matching the row's median colour and spread, measures how each camera shift moves the features
   on that cloud, and adds that change to the row's real features (feature delta). The real features are kept; only
   the change comes from the proxy.
4. `normalise_exposure` brings any photo to the training exposure before features are measured (used live too).
"""
from __future__ import annotations

import numpy as np

from netra.features import colour_features, feature_names

# Training photos: median brightest channel of the tissue (max(R,G,B)/255) per site, measured on the training rows.
# A live photo is scaled in linear light so its tissue reaches this level (bounded, so a very dark photo is not blown up).
TARGET_V = {"eye": 0.81, "palm": 0.71, "nail": 0.79}
EXPOSURE_GAIN_LIMITS = (0.5, 3.0)


def srgb_to_linear(x: np.ndarray) -> np.ndarray:
    x = np.clip(x, 0.0, 1.0)
    return np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4)


def linear_to_srgb(x: np.ndarray) -> np.ndarray:
    x = np.clip(x, 0.0, 1.0)
    return np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(x, 1 / 2.4) - 0.055)


def sample_camera(rng: np.random.Generator, strength: float = 1.0) -> dict:
    """One random 'other camera'. strength=1 covers indoor/outdoor phone photos; 0 is the identity."""
    t = rng.normal()                     # colour temperature: + warm (indoor bulbs), - cool (shade, LEDs)
    return {
        "exposure": float(np.exp(rng.uniform(np.log(0.45), np.log(1.35)) * strength)),
        "wb": np.exp(strength * np.array([0.07 * t + rng.normal(0, 0.025),
                                          rng.normal(0, 0.025),
                                          -0.09 * t + rng.normal(0, 0.025)])),
        "gamma": float(np.exp(strength * rng.uniform(np.log(0.85), np.log(1.18)))),
        "saturation": float(np.exp(strength * rng.uniform(np.log(0.82), np.log(1.22)))),
        "noise": float(strength * rng.uniform(0.0, 3.5)),
    }


def camera_transform(px: np.ndarray, cam: dict, rng: np.random.Generator) -> np.ndarray:
    """px: (n, 3) RGB 0-255 -> the same pixels as the other camera would record them."""
    lin = srgb_to_linear(px.astype(float) / 255.0) * cam["exposure"] * cam["wb"]
    y = (lin @ np.array([0.2126, 0.7152, 0.0722]))[:, None]
    lin = np.clip(y + cam["saturation"] * (lin - y), 0.0, None)
    out = linear_to_srgb(lin) ** cam["gamma"] * 255.0
    if cam["noise"] > 0:
        out = out + rng.normal(0, cam["noise"], out.shape)
    return np.clip(np.round(out), 0, 255)


def tissue_v(px: np.ndarray) -> float:
    return float(np.median(px.max(axis=1)) / 255.0)


def normalise_exposure(px: np.ndarray, site: str) -> np.ndarray:
    """Scale in linear light so the tissue's median brightest channel matches the training photos of this site."""
    v = max(tissue_v(px), 1e-3)
    target = TARGET_V[site]
    gain = float(np.clip(srgb_to_linear(np.array(target)) / srgb_to_linear(np.array(v)), *EXPOSURE_GAIN_LIMITS))
    lin = srgb_to_linear(px.astype(float) / 255.0) * gain
    return np.clip(np.round(linear_to_srgb(lin) * 255.0), 0, 255)


def normalise_image(rgb: np.ndarray, mask: np.ndarray, site: str) -> np.ndarray:
    """normalise_exposure applied to a whole image, with the gain measured on the masked tissue."""
    px = rgb[mask]
    if len(px) == 0:
        return rgb
    v = max(tissue_v(px), 1e-3)
    gain = float(np.clip(srgb_to_linear(np.array(TARGET_V[site])) / srgb_to_linear(np.array(v)),
                         *EXPOSURE_GAIN_LIMITS))
    lin = srgb_to_linear(rgb.astype(float) / 255.0) * gain
    return np.clip(np.round(linear_to_srgb(lin) * 255.0), 0, 255).astype(np.uint8)


def _features_px(px: np.ndarray, cols: list[str]) -> np.ndarray:
    f = colour_features(px[None].astype(np.uint8) if px.ndim == 2 else px, np.ones((1, len(px)), bool))
    return np.array([f[c] for c in cols], float)


def proxy_cloud(row: dict, rng: np.random.Generator, n: int = 400) -> np.ndarray:
    """Pixels whose median colour and red-vs-green spread match a training row (its image is not available)."""
    med = np.array([row["R_med"], row["G_med"], row["B_med"]], float)
    ery = max(row["erythema_index_p90"] - row["erythema_index_p10"], 0.01)
    s_c = ery * np.log(10) / (2 * 1.2816)                   # red-vs-green spread, natural-log units
    z_b = rng.normal(0, 0.09, n)                            # shading / brightness variation across the tissue
    z_c = rng.normal(0, s_c, n)
    logs = np.log(np.maximum(med, 1.0))[None] + np.column_stack([z_b + 0.5 * z_c,
                                                                 z_b - 0.5 * z_c,
                                                                 z_b - 0.3 * z_c + rng.normal(0, 0.03, n)])
    return np.clip(np.round(np.exp(logs)), 0, 255)


def augment_row_features(row: dict, cols: list[str], rng: np.random.Generator, k: int,
                         strength: float = 1.0, normalise: str | None = None) -> np.ndarray:
    """k camera-shifted copies of a training row's features: real features + (features after shift - before), both
    measured on the row's proxy cloud. normalise=site also applies the live exposure normalisation after the shift."""
    base_x = np.array([row[c] for c in cols], float)
    cloud = proxy_cloud(row, rng)
    ref = normalise_exposure(cloud, normalise) if normalise else cloud
    f0 = _features_px(ref, cols)
    out = np.empty((k, len(cols)))
    for i in range(k):
        shifted = camera_transform(cloud, sample_camera(rng, strength), rng)
        if normalise:
            shifted = normalise_exposure(shifted, normalise)
        out[i] = base_x + (_features_px(shifted, cols) - f0)
    return out


def augment_image_features(rgb: np.ndarray, mask: np.ndarray, cols: list[str], rng: np.random.Generator, k: int,
                           strength: float = 1.0, normalise: str | None = None) -> np.ndarray:
    """k camera-shifted copies measured directly on a real photo's tissue pixels (when images are available)."""
    px = rgb[mask].astype(float)
    out = np.empty((k, len(cols)))
    for i in range(k):
        shifted = camera_transform(px, sample_camera(rng, strength), rng)
        if normalise:
            shifted = normalise_exposure(shifted, normalise)
        out[i] = _features_px(shifted, cols)
    return out


def interpolate_same_class(X: np.ndarray, y: np.ndarray, rng: np.random.Generator, n_new: int,
                           k: int = 5) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """SMOTE-style synthetic rows: a random point between a row and one of its k nearest same-class rows.
    Returns (rows, labels, index of the parent row) so cross-validation can keep each synthetic row with its parent."""
    new_x, new_y, parent = [], [], []
    for cls in np.unique(y):
        idx = np.flatnonzero(y == cls)
        Xc = X[idx]
        sd = Xc.std(axis=0) + 1e-9
        Z = Xc / sd
        d = ((Z[:, None, :] - Z[None, :, :]) ** 2).sum(-1)
        np.fill_diagonal(d, np.inf)
        nn = np.argsort(d, axis=1)[:, :k]
        m = int(round(n_new * len(idx) / len(y)))
        a = rng.integers(0, len(idx), m)
        b = nn[a, rng.integers(0, k, m)]
        lam = rng.uniform(0, 1, (m, 1))
        new_x.append(Xc[a] + lam * (Xc[b] - Xc[a]))
        new_y.append(np.full(m, cls))
        parent.append(idx[a])
    return np.vstack(new_x), np.concatenate(new_y), np.concatenate(parent)


__all__ = ["camera_transform", "sample_camera", "augment_row_features", "augment_image_features",
           "normalise_exposure", "normalise_image", "interpolate_same_class", "proxy_cloud", "feature_names"]
