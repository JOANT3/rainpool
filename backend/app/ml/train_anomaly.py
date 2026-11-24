"""Train the sensor anomaly model on synthetic normal data and save it.

    cd backend && python -m app.ml.train_anomaly

The API trains the same model in memory if the file is missing, so this step
is optional. The file is not committed (pickles are tied to library versions).
"""
from __future__ import annotations

import pickle

import numpy as np

from .anomaly import MODEL_FILE, synthetic_normal, train


def main() -> None:
    model = train()
    with open(MODEL_FILE, "wb") as fh:
        pickle.dump(model, fh)
    held_out = synthetic_normal(2000, seed=7)
    flagged = (-model.forest.score_samples(held_out) > model.threshold) | np.array([bool(model.out_of_range(list(x))) for x in held_out])
    print(f"saved {MODEL_FILE.name}; threshold {model.threshold:.3f}; held-out normal flagged: {flagged.mean():.2%}")
    for name, f in {
        "light rain": [0.2, 0.02, 0.1, 29.0, 10],
        "heavy rain, water rising": [2.0, 0.3, 0.8, 27.0, 15],
        "500 mm spike, nothing else moves": [500.0, 0.0, 0.0, 29.0, 15],
        "water +25 cm in a minute": [0.0, 25.0, 0.0, 29.0, 15],
    }.items():
        flag, s, oor = model.is_anomaly(f)
        print(f"  {name:36s} score {s:.3f} out of range {oor} -> {'ANOMALY' if flag else 'ok'}")


if __name__ == "__main__":
    main()
