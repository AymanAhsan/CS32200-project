"""VoiceRecognizer: MFCC features and an SVM (design report 4.1).

A clip becomes one fixed-length vector: the mean and standard deviation over time
of its MFCCs and their deltas. A scaler + SVM pipeline, trained by Trainer, is
pickled with its labels at models/voice.pkl.
"""

from __future__ import annotations

import io
import pickle
from pathlib import Path

import numpy as np

from core import config
from core.auth import AuthError, TrainingError

WEIGHTS = "voice.pkl"

NO_VOICE = "No voice detected, try again"
NO_MODEL = "Voice login is not set up yet (no trained voice model)"


class VoiceSetupError(AuthError):
    """Voice processing is unavailable until its packages are installed."""


def _librosa():
    try:
        import librosa
    except ImportError as error:
        raise VoiceSetupError(
            "Voice clips need librosa. Run `python -m pip install -r requirements.txt` "
            "in the Python environment that runs Streamlit, then restart the app."
        ) from error
    return librosa


def _soundfile():
    try:
        import soundfile
    except ImportError as error:
        raise VoiceSetupError(
            "Voice clips need soundfile. Run `python -m pip install -r requirements.txt` "
            "in the Python environment that runs Streamlit, then restart the app."
        ) from error
    return soundfile


def load_clip(data: bytes) -> np.ndarray:
    """Audio bytes to mono float samples at VOICE_SAMPLE_RATE."""
    soundfile = _soundfile()
    librosa = _librosa()

    try:
        samples, rate = soundfile.read(
            io.BytesIO(data), dtype="float32", always_2d=True
        )
        samples = samples.mean(axis=1)
    except RuntimeError:  # not a format soundfile reads (e.g. webm): try librosa
        try:
            samples, rate = librosa.load(io.BytesIO(data), sr=None, mono=True)
        except Exception as error:
            raise AuthError("That file is not a readable audio clip") from error
    if rate != config.VOICE_SAMPLE_RATE:
        samples = librosa.resample(
            samples, orig_sr=rate, target_sr=config.VOICE_SAMPLE_RATE
        )
    return samples


def voiced(samples: np.ndarray) -> np.ndarray:
    """The clip with leading and trailing silence removed.

    AuthError if what is left is shorter than MIN_VOICE_SECONDS or quieter than
    MIN_VOICE_RMS (a silent or too-short clip).
    """
    librosa = _librosa()

    if samples.size == 0:
        raise AuthError(NO_VOICE)
    trimmed, _ = librosa.effects.trim(samples, top_db=30)
    seconds = trimmed.size / config.VOICE_SAMPLE_RATE
    loudness = float(np.sqrt(np.mean(trimmed**2))) if trimmed.size else 0.0
    if seconds < config.MIN_VOICE_SECONDS or loudness < config.MIN_VOICE_RMS:
        raise AuthError(NO_VOICE)
    return trimmed


def features(samples: np.ndarray) -> np.ndarray:
    """One vector per clip: mean and std of MFCCs and deltas over time."""
    librosa = _librosa()

    mfcc = librosa.feature.mfcc(
        y=samples, sr=config.VOICE_SAMPLE_RATE, n_mfcc=config.VOICE_MFCC
    )
    delta = librosa.feature.delta(mfcc, mode="nearest")
    frames = np.vstack([mfcc, delta])
    return np.concatenate([frames.mean(axis=1), frames.std(axis=1)])


def clip_features(data: bytes) -> np.ndarray:
    """Audio bytes to a feature vector; AuthError if the clip is unusable."""
    return features(voiced(load_clip(data)))


def train(vectors: list[np.ndarray], labels: list[str]):
    """Fit scaler + SVM. Needs at least two classes and two clips per class."""
    from sklearn.calibration import CalibratedClassifierCV
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from sklearn.svm import SVC

    classes = sorted(set(labels))
    if len(classes) < 2:
        raise TrainingError(
            "Voice training needs clips from at least two people "
            f"(add stranger clips to data/voices/{config.UNKNOWN_LABEL}/)"
        )
    smallest = min(labels.count(c) for c in classes)
    if smallest < 2:
        raise TrainingError("Voice training needs at least two clips per person")
    # Calibration turns SVM scores into probabilities (the login confidence).
    svm = SVC(kernel="rbf", C=10, class_weight="balanced")
    model = make_pipeline(
        StandardScaler(),
        CalibratedClassifierCV(svm, cv=min(3, smallest), ensemble=False),
    )
    model.fit(np.vstack(vectors), labels)
    return model


class VoiceRecognizer:
    def __init__(self, models_dir: Path | str | None = None) -> None:
        self.models_dir = Path(models_dir or config.MODELS_DIR)
        self._model = None
        self._mtime: float | None = None

    def _load(self):
        path = self.models_dir / WEIGHTS
        if not path.exists():
            raise AuthError(NO_MODEL)
        mtime = path.stat().st_mtime
        if self._model is None or mtime != self._mtime:
            with path.open("rb") as file:
                self._model = pickle.load(file)
            self._mtime = mtime
        return self._model

    def classify(self, vector: np.ndarray) -> tuple[str | None, float]:
        """(user_id, confidence) for a feature vector; None for a stranger."""
        model = self._load()
        probabilities = model.predict_proba(vector.reshape(1, -1))[0]
        best = int(np.argmax(probabilities))
        label = str(model.classes_[best])
        confidence = float(probabilities[best])
        return (None if label == config.UNKNOWN_LABEL else label), confidence

    def predict(self, data: bytes) -> tuple[str | None, float]:
        """Clip bytes to (user_id, confidence). AuthError if silent or too short."""
        return self.classify(clip_features(data))
