"""Give an existing account (e.g. a seeded su1/rc1/vc1) face photos and/or voice clips.

Put at least N photos (jpg/png) and/or N clips (wav, ...) in folders, then run:

    python scripts/enroll.py su1 --faces path/to/photos --voices path/to/clips
    python scripts/enroll.py rc1 --faces ...
    python scripts/train_face.py && python scripts/train_voice.py

Unusable samples (no face, silent or too-short clip) are skipped. Retrain once
everyone is enrolled, or pass --train to retrain straight away.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import config
from core import models as m
from core.auth import AuthError, TrainingError
from core.auth.service import AuthService
from core.store import Store


def read_folder(folder: str | Path | None, extensions: frozenset[str]) -> list[bytes]:
    if not folder:
        return []
    paths = sorted(Path(folder).iterdir())
    return [
        p.read_bytes()
        for p in paths
        if p.is_file() and p.suffix.lower().lstrip(".") in extensions
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("user_id")
    parser.add_argument("--faces", help="folder of face photos")
    parser.add_argument("--voices", help="folder of voice clips")
    parser.add_argument("--train", action="store_true", help="retrain afterwards")
    args = parser.parse_args()

    faces = read_folder(args.faces, config.IMAGE_EXTENSIONS)
    voices = read_folder(args.voices, config.AUDIO_EXTENSIONS)
    service = AuthService(Store())
    try:
        saved = service.enroll(args.user_id, faces, voices)
    except AuthError as error:
        print(error)
        return 1
    for kind in (m.FACE, m.VOICE):
        count = sum(s.kind == kind for s in saved)
        if count:
            print(f"Saved {count} {kind} samples for {args.user_id}")
    if args.train:
        kinds = sorted({s.kind for s in saved})
        try:
            for model in service.trainer.retrain(kinds):
                print(f"Retrained {model.file_path} (version {model.version})")
        except TrainingError as error:
            print(f"Training failed: {error}")
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
