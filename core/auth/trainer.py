"""Trainer: retrain the face and voice models from the saved samples.

Training data is every face photo / voice clip in samples.json, plus any stranger
samples in data/faces/_unknown/ and data/voices/_unknown/ (the "not a user" class).
A new model is written to a temp file and swapped in only once training succeeds,
so a failed retrain leaves the previous model working.
"""

from __future__ import annotations

import os
import pickle
import random
import shutil
from collections import defaultdict
from collections.abc import Callable, Iterable
from pathlib import Path

import numpy as np

from core import config
from core import models as m
from core.auth import AuthError, TrainingError, voice
from core.auth.face import (
    CLASSIFIER_WEIGHTS,
    FaceRecognizer,
    FaceSetupError,
    encode_jpg,
)
from core.store import Store

FaceFit = Callable[[Path, Path], None]  # (dataset_dir, output_weights) -> None

START_WEIGHTS = "yolo11n-cls.pt"  # downloaded once into models/, which is gitignored

FOLDERS = {m.FACE: "faces", m.VOICE: "voices"}
EXTENSIONS = {m.FACE: config.IMAGE_EXTENSIONS, m.VOICE: config.AUDIO_EXTENSIONS}


def fit_yolo(dataset: Path, output: Path) -> None:
    """Train yolo11n-cls on dataset/{train,val}/<label>/ and save best weights."""
    try:
        from ultralytics import YOLO
    except ImportError as error:
        raise TrainingError("Face training needs the ultralytics package") from error
    runs = output.parent / "runs"
    # A full path makes Ultralytics download the start weights into models/
    # instead of whatever folder training was started from.
    YOLO(str(output.parent / START_WEIGHTS)).train(
        data=str(dataset),
        epochs=config.FACE_EPOCHS,
        imgsz=config.FACE_IMAGE_SIZE,
        batch=16,
        device="cpu",
        project=str(runs),
        name="face",
        exist_ok=True,
        plots=False,
        verbose=False,
    )
    best = runs / "face" / "weights" / "best.pt"
    if not best.exists():
        raise TrainingError("Face training finished without saving a model")
    shutil.copyfile(best, output)


def split(items: list, share: float, rng: random.Random) -> tuple[list, list]:
    """(train, val) with at least one item in each; one item goes in both."""
    items = items[:]
    rng.shuffle(items)
    if len(items) < 2:
        return items, items
    count = min(len(items) - 1, max(1, round(len(items) * share)))
    return items[count:], items[:count]


class Trainer:
    def __init__(
        self,
        store: Store,
        models_dir: Path | str | None = None,
        face: FaceRecognizer | None = None,
        fit_face: FaceFit = fit_yolo,
    ) -> None:
        self.store = store
        self.models_dir = Path(models_dir or config.MODELS_DIR)
        self.face = face or FaceRecognizer(self.models_dir)
        self.fit_face = fit_face

    # --- Training data --------------------------------------------------------

    def samples(self, kind: str) -> dict[str, list[tuple[str, bytes]]]:
        """{label: [(trained_on id, file bytes)]} for one kind, strangers included."""
        found: dict[str, list[tuple[str, bytes]]] = defaultdict(list)
        for sample in self.store.load("samples"):
            if sample.kind != kind:
                continue
            path = self.store.path(sample.file_path)
            if path.exists():
                tag = f"{sample.user_id}:{sample.sample_no}"
                found[sample.user_id].append((tag, path.read_bytes()))
        strangers = self.store.data_dir / FOLDERS[kind] / config.UNKNOWN_LABEL
        if strangers.is_dir():
            for path in sorted(strangers.iterdir()):
                if (
                    path.is_file()
                    and path.suffix.lower().lstrip(".") in EXTENSIONS[kind]
                ):
                    found[config.UNKNOWN_LABEL].append(("", path.read_bytes()))
        return dict(found)

    def stranger_count(self, kind: str) -> int:
        """How many stranger samples are in data/<faces|voices>/_unknown/."""
        folder = self.store.data_dir / FOLDERS[kind] / config.UNKNOWN_LABEL
        if not folder.is_dir():
            return 0
        return sum(
            path.is_file() and path.suffix.lower().lstrip(".") in EXTENSIONS[kind]
            for path in folder.iterdir()
        )

    def _record(self, kind: str, path: Path, tags: Iterable[str]) -> m.AIModel:
        model_id = f"{kind}_classifier"
        old = next(
            (x for x in self.store.load("models") if x.model_id == model_id), None
        )
        version = str(int(old.version) + 1) if old and old.version.isdigit() else "1"
        record = m.AIModel(
            model_id=model_id,
            name="YOLO face classifier"
            if kind == m.FACE
            else "MFCC + SVM voice classifier",
            task=f"{kind} login",
            file_path=str(path),
            trained_at=m.now(),
            version=version,
            trained_on=[t for t in tags if t],
        )
        self.store.save_model(record)
        return record

    @staticmethod
    def _need_two(found: dict, kind: str) -> None:
        if len(found) < 2:
            folder = f"data/{FOLDERS[kind]}/{config.UNKNOWN_LABEL}/"
            samples = "clear JPG or PNG photos" if kind == m.FACE else "recorded clips"
            raise TrainingError(
                f"{kind.capitalize()} training needs samples from at least two people. "
                f"Add {samples} of a different person to {folder} with their permission, "
                "or enroll another existing account first."
            )

    # --- Face -----------------------------------------------------------------

    def train_face(self) -> m.AIModel:
        found = self.samples(m.FACE)
        self._need_two(found, m.FACE)
        usable = {}
        for label, items in found.items():
            crops = []
            for tag, data in items:
                try:
                    crops.append((tag, encode_jpg(self.face.crop(data))))
                except FaceSetupError:
                    raise
                except AuthError:
                    continue  # no face in this photo: leave it out
            if crops:
                usable[label] = crops
            elif label != config.UNKNOWN_LABEL:
                raise TrainingError(f"No usable face photos for {label}")
        self._need_two(usable, m.FACE)

        self.models_dir.mkdir(parents=True, exist_ok=True)
        dataset = self.models_dir / "face_dataset"
        shutil.rmtree(dataset, ignore_errors=True)
        rng = random.Random(0)
        tags = []
        for label, crops in usable.items():
            train, val = split(crops, config.FACE_VAL_SHARE, rng)
            for part, chosen in (("train", train), ("val", val)):
                folder = dataset / part / label
                folder.mkdir(parents=True, exist_ok=True)
                for number, (_, crop) in enumerate(chosen, 1):
                    (folder / f"{number:03d}.jpg").write_bytes(crop)
            tags += [tag for tag, _ in crops]

        target = self.models_dir / CLASSIFIER_WEIGHTS
        temp = target.with_suffix(".tmp")
        try:
            self.fit_face(dataset, temp)
            os.replace(temp, target)
        except TrainingError:
            raise
        except Exception as error:
            raise TrainingError(f"Face training failed: {error}") from error
        finally:
            temp.unlink(missing_ok=True)
        return self._record(m.FACE, target, tags)

    # --- Voice ----------------------------------------------------------------

    def train_voice(self) -> m.AIModel:
        found = self.samples(m.VOICE)
        self._need_two(found, m.VOICE)
        vectors: list[np.ndarray] = []
        labels: list[str] = []
        tags = []
        for label, items in found.items():
            for tag, data in items:
                try:
                    vectors.append(voice.clip_features(data))
                except AuthError:
                    continue  # silent or unreadable clip: leave it out
                labels.append(label)
                tags.append(tag)
        model = voice.train(vectors, labels)
        self.models_dir.mkdir(parents=True, exist_ok=True)
        target = self.models_dir / voice.WEIGHTS
        temp = target.with_suffix(".tmp")
        with temp.open("wb") as file:
            pickle.dump(model, file)
        os.replace(temp, target)
        return self._record(m.VOICE, target, tags)

    # --- Both -----------------------------------------------------------------

    def retrain(self, kinds: Iterable[str] = (m.FACE, m.VOICE)) -> list[m.AIModel]:
        """Retrain the given models, all or nothing.

        If any of them fails, every model file is put back as it was and
        TrainingError is raised.
        """
        steps = {m.FACE: self.train_face, m.VOICE: self.train_voice}
        files = [self.models_dir / CLASSIFIER_WEIGHTS, self.models_dir / voice.WEIGHTS]
        backups = {}
        for path in files:
            if path.exists():
                backups[path] = path.with_suffix(path.suffix + ".bak")
                shutil.copy2(path, backups[path])
        try:
            return [steps[kind]() for kind in kinds]
        except Exception as error:
            for path in files:
                if path in backups:
                    os.replace(backups.pop(path), path)
                else:
                    path.unlink(missing_ok=True)
            if isinstance(error, TrainingError):
                raise
            raise TrainingError(f"Training failed: {error}") from error
        finally:
            for backup in backups.values():
                backup.unlink(missing_ok=True)
