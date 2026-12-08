# CNN vs classical colour features (eye model, December 2026)

Suggested by our teacher: does a convolutional neural network (CNN) screen anaemia from conjunctiva photos better than
the hand-crafted colour features the app uses?

## Method
- **CNN:** MobileNetV2, pretrained on ImageNet (1.4 million everyday photos), from the ONNX Model Zoo (`mobilenetv2-12`).
- **Transfer learning:** the CNN is used as a fixed feature extractor. Each photo becomes the 1,280 numbers of its last pooling layer, and a small classifier (logistic regression, SVM or Extra Trees, after PCA to 64 dimensions) learns anaemic vs not from those numbers. The CNN's own layers were not retrained: with about 500 photos that tends to overfit, and it needs PyTorch and a GPU.
- **Same input for every photo:** only the eyelid tissue, background black, cropped, padded to a square, 224 × 224 pixels.
- **Data:** the 515 Ghana conjunctiva originals, plus the dataset's 3,729 rotated copies as training-only rows, grouped by child. The CP-AnemiC raw photos are not on this machine, so both models are compared on the Ghana photos only.
- **Camera robustness, identical for both models:** each training photo is also shown through 4 simulated phone cameras, and each test photo through 3 others ("camera-shifted").
- **Evaluation:** 5-fold grouped cross-validation (copies of a child never on both sides), repeated with 3 random splits. External test on the ImageHB sample: 26 Indian children, phone photos, measured Hb.

Script: `python -m scripts.cnn_eye --ghana <folder> --imagehb <folder> --model <mobilenetv2_features.onnx>`.
Results: `outputs/results/cnn_eye.json`.

## Results (AUC; mean of 3 splits)
| Model | Held-out photos | Camera-shifted | ImageHB (26 children) |
|---|---|---|---|
| **Colour features (current app model family)** | **0.827** | **0.671** | 0.497 |
| CNN + logistic regression | 0.586 | 0.589 | 0.621 |
| CNN + SVM | 0.642 | 0.649 | 0.533 |
| CNN + Extra Trees | 0.640 | 0.646 | 0.598 |
| CNN + colour features (logistic regression) | 0.612 | 0.612 | 0.604 |

The camera-shifted scores barely change between splits: colour 0.664–0.680, CNN + SVM 0.643–0.660.

## Interpretation
- **On held-out photos the colour features are much better** (0.83 vs at most 0.64). A CNN pretrained on everyday objects learns shapes and textures; pallor is a subtle colour difference, which the colour features measure directly. About 500 photos are too few for the CNN features to adapt.
- **On camera-shifted photos the gap shrinks** (0.67 vs 0.65). CNN features depend less on exact colour, so they lose less when the camera changes, but they start lower.
- **On the 26 Indian children the CNN variants score a little higher** (0.53–0.62 vs 0.50). With 26 children the uncertainty is about ±0.2, so this does not show that the CNN transfers better.
- **Decision:** the app keeps the colour-feature models. The CNN is documented as a tested alternative.

## What could make a CNN worth it
Fine-tuning the CNN's layers needs thousands of labelled photos from the target population, such as the full ImageHB set (27,000 images), plus a GPU. The published Ghana-dataset CNN papers report accuracies near 99%, but they put rotated copies of the same child in both training and test, which inflates the score. Under the grouped testing used here, that effect is removed.
