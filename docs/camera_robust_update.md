# Camera-robust retraining (December 2026)

## The problem
Healthy people photographed with a phone camera were coming out **Refer (anaemic)**. The training photos are very
bright (CP-AnemiC eyelids: median red channel about 248 of 255). A normal phone photo is darker and usually warmer,
and the old model, trained on raw colour only, read that as pallor.

## What changed
| Part | File |
|---|---|
| Camera simulation (exposure, white balance, tone, saturation, noise) and synthetic rows | `src/netra/camera_aug.py` |
| New model: soft vote of HistGradientBoosting, ExtraTrees, RandomForest and logistic regression, calibrated, with spread features that ignore colour casts | `src/netra/robust.py` |
| Retraining + honest evaluation | `scripts/train_robust.py` |
| Live photos: exposure brought to the training level before measuring | `src/netra/screening.py` (`features`) |
| Extra datasets (all photo sets you listed) | `scripts/ingest_external.py` |
| Blood-count datasets (Lucknow, Noakhali, Chattogram, Yemen, Iraq, NHANES) | `scripts/train_cbc.py` |
| Ghana palm and nail features, recovered from the old model bundles | `outputs/features_ghana_palm.csv`, `outputs/features_ghana_nail.csv` |

Training data now (files in `outputs/datasets/train_<site>.csv`, column `synthetic` = 1 for synthetic patients):

| Site | Real photos | Synthetic patients | Dataset | Training rows incl. 16 camera-shifted copies per real photo |
|---|---|---|---|---|
| Eye | 220 | 780 | 1,000 | 4,520 |
| Palm | 522 | 478 | 1,000 | 9,352 |
| Nail | 530 | 470 | 1,000 | 9,480 |

Synthetic patients (`src/netra/synthetic.py`): a point between a real patient and one of its 5 nearest real patients of
the same class, seen through a mildly different simulated camera; eye patients get an interpolated Hb. Change the size
with `python -m scripts.train_robust --target 1500`. Real rows are weighted so they count as much as all synthetic
rows together. In cross-validation, synthetic patients are made only from the training fold and never scored.

## Results (5-fold grouped CV, scored only on real held-out photos)
"Camera-shifted" = the same held-out photos as six random other phones would record them.

| Site | Model | Clean AUC | Camera-shifted AUC | Healthy flagged anaemic (camera-shifted) |
|---|---|---|---|---|
| Eye | old | 0.72 | 0.62 | 61% |
| Eye | new | 0.71 | 0.71 | 50% |
| Palm | old | 0.79 | 0.64 | 64% |
| Palm | new | 0.82 | 0.74 | 41% |
| Nail | old | 0.75 | 0.62 | 66% |
| Nail | new | 0.71 | 0.68 | 51% |

Full numbers: `outputs/results/robust_models.json`. Growing each site to 1,000 patients with synthetic patients left
these numbers within about 0.01 of the run without them: synthetic rows add variety, but only new real photos add
new information.

## Adding the other datasets
1. Download each one from its link (in `scripts/ingest_external.py`, REGISTRY) and unpack it to `data/external/<key>/`.
2. Run **Ingest external datasets**, then **Train camera-robust models** (PyCharm run configurations), or
   `python -m scripts.ingest_external` then `python -m scripts.train_robust`.
3. Blood-count tables: put them in `data/external/<key>/` and run **Train CBC model**.

AneRBC (blood-smear microscopy) and NFHS-5 (survey, needs DHS approval) cannot train a camera-photo model and are skipped.

## Taking a good photo
No flash, even daylight or a bright room, fill the frame with the inner eyelid (or palm or nail bed), hold steady.
A blown-out flash photo still loses the redness information and can read as pale.
