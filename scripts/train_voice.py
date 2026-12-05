"""Retrain the voice classifier from data/voices/<user_id>/ (and data/voices/_unknown/).

Run:  python scripts/train_voice.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import models as m
from core.auth import TrainingError
from core.auth.trainer import Trainer
from core.store import Store


def main() -> int:
    try:
        (model,) = Trainer(Store()).retrain([m.VOICE])
    except TrainingError as error:
        print(f"Voice training failed: {error}")
        return 1
    people = sorted({tag.split(":")[0] for tag in model.trained_on})
    print(f"Saved {model.file_path} (version {model.version})")
    print(f"Trained on {len(model.trained_on)} samples from: {', '.join(people)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
