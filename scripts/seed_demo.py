"""Create an isolated bookstore demo and train login from staged samples."""

from __future__ import annotations

import argparse
import sys
from dataclasses import replace
from pathlib import Path
from shutil import copy2
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import config
from core import models as m
from core.auth import AuthError, TrainingError
from core.store import Store, StoreError
from scripts.seed_users import seed

REPORT_RATINGS = (("gb1342", 5), ("gb98", 1))
REGISTRATION_ID = "demo_guest"
BIOMETRIC_INPUT = config.ROOT_DIR / ".demo" / "seeded-biometrics"


def enroll_demo(
    source: Store, store: Store, sample_dir: Path, destination: Path
) -> None:
    """Train only the modalities supplied for the seeded accounts."""
    from core.auth.face import DETECT_WEIGHTS, FaceRecognizer
    from core.auth.service import AuthService
    from core.auth.trainer import START_WEIGHTS, Trainer
    from scripts.enroll import read_folder

    models_dir = store.data_dir.parent / "models"
    face = FaceRecognizer(models_dir)
    trainer = Trainer(store, models_dir=models_dir, face=face)
    auth = AuthService(store, face=face, trainer=trainer)
    kinds: set[str] = set()

    for user in store.load("users"):
        faces = sample_dir / user.user_id / "faces"
        voices = sample_dir / user.user_id / "voices"
        photos = read_folder(faces if faces.is_dir() else None, config.IMAGE_EXTENSIONS)
        clips = read_folder(
            voices if voices.is_dir() else None, config.AUDIO_EXTENSIONS
        )
        if not photos and not clips:
            continue
        try:
            if photos and not models_dir.exists():
                models_dir.mkdir()
                for name in (DETECT_WEIGHTS, START_WEIGHTS):
                    weights = source.data_dir.parent / "models" / name
                    if weights.is_file():
                        copy2(weights, models_dir / name)
            kinds.update(
                sample.kind for sample in auth.enroll(user.user_id, photos, clips)
            )
        except AuthError as error:
            raise AuthError(f"Enrollment for {user.user_id} failed: {error}") from error

    if kinds:
        source.copy_unknown_biometrics(store)
        for model in trainer.retrain(sorted(kinds)):
            final_path = destination / "models" / Path(model.file_path).name
            store.save_model(replace(model, file_path=str(final_path)))


def seed_demo(source: Store, directory: Path, sample_dir: Path | None = None) -> None:
    """Publish a fresh demo directory after all the fixture data is ready."""
    directory = directory.resolve()
    if directory.is_relative_to(source.data_dir):
        raise StoreError("Choose a demo directory outside the source data directory.")
    if directory.exists():
        raise FileExistsError(f"{directory} already exists. Choose a new directory.")

    directory.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".demo-seed-", dir=directory.parent) as staging:
        staged = Path(staging) / "demo"
        store = Store(staged / "data")
        source.copy_catalogue_assets(store)
        for book_id, _ in REPORT_RATINGS:
            if store.get_book(book_id) is None:
                raise StoreError(
                    f"The source catalogue is missing demo title {book_id}."
                )

        seed(store)
        for book_id, stars in REPORT_RATINGS:
            for _ in range(3):
                store.save_rating(m.Rating(None, book_id, stars), weight=1.0)
        if sample_dir is not None and sample_dir.is_dir():
            enroll_demo(source, store, sample_dir, directory)
        staged.rename(directory)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="new directory for the demo")
    parser.add_argument(
        "--no-biometrics",
        action="store_true",
        help="seed accounts without training login",
    )
    args = parser.parse_args()
    directory = args.directory.resolve()
    try:
        seed_demo(
            Store(config.ROOT_DIR / "data"),
            directory,
            sample_dir=None if args.no_biometrics else BIOMETRIC_INPUT,
        )
    except (OSError, StoreError, AuthError, TrainingError) as error:
        parser.exit(1, f"Could not create the demo: {error}\n")

    print(f"Demo created at {directory}")
    print(f"Use {REGISTRATION_ID} as the new user ID in Register.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
