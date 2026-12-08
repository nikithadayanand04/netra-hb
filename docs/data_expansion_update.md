# Larger synthetic dataset and six-model ensemble (December 2026)

Follow-up to [camera_robust_update.md](camera_robust_update.md).

## What changed
| Part | File |
|---|---|
| Synthetic patients per site raised from 1,000 to **3,000** (real + synthetic, before camera-shifted copies) | `scripts/train_robust.py` (`TARGET_PATIENTS`) |
| Second synthetic generator: a Gaussian mixture fitted to each class (`--generator gmm` or `mix`) | `src/netra/synthetic.py` (`make_patients_gmm`, `make_mixed`) |
| Two new ensemble members: **SVM** (RBF kernel) and **KNN** (k = 25, distance-weighted), so six in all | `src/netra/robust.py` |
| New training files: 3,000 rows per site (`synthetic` = 1 marks synthetic rows) | `outputs/datasets/train_<site>.csv` |
| New model bundles. The previous ones are kept for comparison | `outputs/models/screen_*.joblib`, `outputs/models/previous/` |

Training data now:

| Site | Real photos | Synthetic patients | Dataset | Training rows incl. 16 camera-shifted copies per real photo |
|---|---|---|---|---|
| Eye | 220 | 2,780 | 3,000 | 6,520 |
| Palm | 522 | 2,478 | 3,000 | 11,352 |
| Nail | 530 | 2,470 | 3,000 | 11,480 |

Retrain with `python -m scripts.train_robust`. Options include `--target N`, `--generator smote|gmm|mix` and `--no-save`.

## Results (5-fold grouped CV, scored only on real held-out photos)
Synthetic rows are made from the training fold only and are never scored.

| Site | Version | Clean AUC | Camera-shifted AUC | Camera-shifted balanced accuracy | Healthy flagged anaemic (camera-shifted) |
|---|---|---|---|---|---|
| Eye | before (1,000, 4 models) | 0.705 | 0.714 | 0.661 | 50% |
| Eye | **now** (3,000, 6 models) | 0.716 | 0.724 | 0.670 | 44% |
| Palm | before | 0.818 | 0.737 | 0.664 | 41% |
| Palm | **now** | 0.809 | 0.742 | 0.665 | 41% |
| Nail | before | 0.712 | 0.683 | 0.620 | 51% |
| Nail | **now** | 0.718 | 0.695 | 0.630 | 49% |

Full numbers: `outputs/results/robust_models.json`. The mixed-generator run is in `outputs/results/experiment_mix_3000.json`.

## What the experiments showed
- **More synthetic data on its own did not help.** With the old four-model ensemble, 1,000, 3,000 and 5,000 patients per site, using SMOTE-style, Gaussian-mixture or mixed generators, all scored within about ±0.01 AUC of one another. Synthetic patients are made from the same real photos, so they carry no new information about anaemia.
- **The gain comes from the SVM and KNN members.** Of six ensembles tried, adding these two gave the best camera-shifted result at all three sites. The gain is small (+0.005 to +0.012 AUC) and comparable to fold-to-fold noise. Because the best of six options was chosen, these figures are slightly optimistic.
- **Only new real photos can raise accuracy meaningfully.** The public datasets listed in `scripts/ingest_external.py` (Eyes-defy-anemia, Ghana conjunctiva, the Faridabad set and others) are the way to do that: download them to `data/external/<key>/`, then run `python -m scripts.ingest_external` and `python -m scripts.train_robust`.

## How to describe the data
**1,552 distinct real photos**: eye 500 (220 CP-AnemiC + 280 new Ghana conjunctiva), palm 522, nail 530. The eye model also trains on the Ghana dataset's 3,729 rotated or copied versions and on the 235 Ghana copies of CP-AnemiC images. Every site is augmented with synthetic patients and camera-simulated copies. Copies and synthetic rows are augmentation, not extra real patients. (Before the Ghana addition: 1,272 real photos.)

## Note
The new bundles are larger (about 15–30 MB each, previously 5–12 MB) because SVM and KNN store training rows.

# Added: Ghana conjunctiva dataset for the eye model (December 2026)

**Source:** *Application of Machine Learning in Detecting Iron Deficiency Anemia Using Conjunctiva image Dataset from Ghana*, Mendeley Data, DOI [10.17632/nt7r8hv2pz.1](https://doi.org/10.17632/nt7r8hv2pz.1), licence CC BY 4.0. Children under 6. Labels come from the dataset's file names (Anemic / Non-anemic); the images have no Hb value.

**Script:** `python -m scripts.add_ghana_eye "<unzipped folder>"`, then `python -m scripts.train_robust --sites eye`.

## What went in
| | Count |
|---|---|
| Images in the download | 4,262 |
| Original photos used as real rows | 515 (293 anaemic, 222 not) |
| ... of which the same image as a CP-AnemiC photo | 235 (Ghana label agrees with the CP-AnemiC Hb label for 97.8%) |
| ... genuinely new photos | 280 |
| The dataset's own rotated or copied versions, used as training-only rows | 3,729 |
| Dropped: re-crops of one child that carry both labels | 18 |

**Grouping.** No photo was removed for being a duplicate. Every copy is put in the same cross-validation group as its original, and every photo matching a CP-AnemiC image (standardised colour-feature distance below 0.10) shares that image's group. Copies of one child are therefore never in the training fold and the test fold together, so the scores below are not inflated by duplicates.

## Result (eye; CP-AnemiC photos scored, mean of 3 random fold splits)
| | Clean AUC | Camera-shifted AUC | Camera-shifted balanced accuracy | Healthy flagged anaemic |
|---|---|---|---|---|
| Without Ghana | 0.712 | 0.732 | 0.656 | 45% |
| **With Ghana** | **0.757** | **0.749** | **0.671** | **38%** |

The improvement appeared in all three splits (`outputs/results/eye_ghana_repeats.json`). The saved model (seed 42) scores 0.760 clean and 0.762 camera-shifted on CP-AnemiC, and 0.799 / 0.783 on the Ghana originals (`outputs/results/robust_models.json`, `by_source`).

**Eye model training data now:** 735 real rows (220 CP-AnemiC + 515 Ghana originals; 500 distinct photos: 220 CP-AnemiC + 280 new Ghana), 3,729 dataset copies, 2,265 synthetic patients and camera-simulated copies, for 18,474 training rows in all. The eye bundle is now about 39 MB.

**Caveats.** The Ghana labels are folder labels rather than measured Hb. The Ghana set comes from the same research group as the palm and nail sets.

# Tried: Yakimov fingernail dataset (not used in the saved model)

**Source:** Yakimov B. et al., *Dataset of human skin and fingernails images for non-invasive haemoglobin level assessment*, Scientific Data 11:1070 (2024), figshare DOI [10.6084/m9.figshare.c.6760179](https://doi.org/10.6084/m9.figshare.c.6760179), licence CC0. 250 adults aged 18–95, Russia, with venous Hb.

**Script:** `python -m scripts.add_yakimov_nail "<unzipped folder>"`. It writes one row per patient from the three marked nail plates. Labels use Hb < 12 g/dL, because the dataset holds no sex or age: 69 anaemic, 181 not.

**Result (nail; Ghana nail photos scored, mean of 3 random fold splits):**
| | Clean AUC | Camera-shifted AUC | Healthy flagged anaemic |
|---|---|---|---|
| Without Yakimov | 0.724 | 0.684 | 51% |
| With Yakimov | 0.693 | 0.649 | 64% |

Adding it made the nail model worse in all three splits (`outputs/results/nail_external_repeats.json`). The likely cause is the population: older adults instead of children under 6, and a different lighting setup. The features are kept in `outputs/external/excluded/` and are not read by training.

# External test: ImageHB public sample (not used for training)

**Source:** ImageHB, https://bdtd.github.io/ImageHB, public "DATASET SAMPLE" folder on Google Drive. 26 Indian children with a full blood count, photographed by phone: left and right eye, nail and palm. The authors state no licence, so the sample is used only to evaluate.

**Script:** `python -m scripts.imagehb_external_test "<sample folder>" --overlays <dir>`. Labels use WHO cut-offs by age and sex: 13 of the 26 children are anaemic. The tissue is chosen with the app's own tap-and-grow selection, with the tap automated.

**Result** (`outputs/results/imagehb_external.json`), after tissue selection was fixed: eyelid = automatic pink-band mask (51 of 52 photos correct), nail = tap points picked by hand on the left-hand photos (23 of 26 correct), palm = centre tap (all correct). Selections that missed the tissue are listed in `BAD_SELECTION` and left out.

| Site | Photos | AUC | Sensitivity | Specificity |
|---|---|---|---|---|
| Eye | 51 | 0.56 | 0.62 | 0.38 |
| Nail | 23 | 0.50 | — | — |
| Palm | 52 | 0.45 | 0.77 | 0.35 |

## Why the models do not transfer, and what was tried
- **Colour shift.** ImageHB tissue is far less red than the training photos: CIELAB a* is about 9 vs 14 for palm, 6 vs 12.5 for nail and 19 vs 25 for eyelid. The models read this as pallor and refer most children.
- **Weak signal.** Within the 26 children no colour feature tracks Hb reliably (largest |Spearman ρ| 0.33, not significant). Even within CP-AnemiC the strongest single feature has ρ = 0.21.
- **Feature sets that cancel a colour cast** (spreads, within-photo contrasts, chromaticity), each with logistic regression and random forest: no combination transferred reliably. The best was 0.68 for one eye model, which is what chance gives among 18 tries on 26 children.
- **Unlabelled device calibration** (shift the features to the training average, or the average and spread, leaving each child out): this changed the referral balance but not the AUC.
- **Unfamiliar-photo warning.** It flagged 0% of these photos, because the camera-simulated training copies cover their colour range.

**Conclusion.** With the data available, the models cannot be made to work reliably on phone photos of Indian children. Colour features carry little anaemia signal that survives a change of population and camera. Making that work needs labelled photos from the target population: the full ImageHB set, or locally collected photos with point-of-care Hb, ideally with a colour reference card in each photo. Until then the app should be presented as a research prototype whose results must be confirmed with a blood Hb test, which is how the app already words its results.

