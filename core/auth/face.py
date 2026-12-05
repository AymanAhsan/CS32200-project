"""FaceRecognizer: find the face in a photo, then classify it (design report 4.1).

Detection uses YOLO face weights at models/face_detect.pt when present (for example
yolov8n-face), and otherwise OpenCV's bundled Haar cascade. Classification uses a
YOLO classifier (yolo11n-cls) trained by Trainer on each user's face crops and saved
at models/face.pt. Ultralytics is imported only when a YOLO model is needed, so the
rest of the app runs without it.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from core import config
from core.auth import AuthError

DETECT_WEIGHTS = "face_detect.pt"
CLASSIFIER_WEIGHTS = "face.pt"

NO_FACE = "No face detected, try again"
NO_MODEL = "Face login is not set up yet (no trained face model)"
NO_DETECTOR = (
    "No face detector found: add models/face_detect.pt or install opencv-python 4.x"
)


class FaceSetupError(AuthError):
    """Photo processing is unavailable until its dependencies are set up."""


def _opencv():
    try:
        import cv2
    except ImportError as error:
        raise FaceSetupError(
            "Face photos need OpenCV. Run `python -m pip install -r requirements.txt` "
            "in the Python environment that runs Streamlit, then restart the app."
        ) from error
    return cv2


def decode_image(data: bytes) -> np.ndarray:
    """Photo bytes (jpg/png) to a BGR array."""
    if not data:
        raise AuthError("That file is not a readable image")
    cv2 = _opencv()

    image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise AuthError("That file is not a readable image")
    return image


def encode_jpg(image: np.ndarray) -> bytes:
    cv2 = _opencv()

    ok, buffer = cv2.imencode(".jpg", image)
    if not ok:
        raise AuthError("Could not encode the face image")
    return buffer.tobytes()


def widen(box: tuple[int, int, int, int], shape: tuple[int, ...], margin: float):
    """Grow an (x1, y1, x2, y2) box by margin on each side, kept inside the image."""
    x1, y1, x2, y2 = box
    dx, dy = (x2 - x1) * margin, (y2 - y1) * margin
    height, width = shape[:2]
    return (
        max(0, int(x1 - dx)),
        max(0, int(y1 - dy)),
        min(width, int(x2 + dx)),
        min(height, int(y2 + dy)),
    )


def largest(boxes: list[tuple[int, int, int, int]]):
    """The box with the biggest area, or None."""
    return max(boxes, key=lambda b: (b[2] - b[0]) * (b[3] - b[1]), default=None)


class FaceRecognizer:
    def __init__(self, models_dir: Path | str | None = None) -> None:
        self.models_dir = Path(models_dir or config.MODELS_DIR)
        self._detector = None
        self._classifier = None
        self._classifier_mtime: float | None = None

    # --- Detection ------------------------------------------------------------

    def _boxes(self, image: np.ndarray) -> list[tuple[int, int, int, int]]:
        weights = self.models_dir / DETECT_WEIGHTS
        if weights.exists():
            if self._detector is None:
                from ultralytics import YOLO

                self._detector = YOLO(str(weights))
            result = self._detector.predict(image, verbose=False)[0]
            return [tuple(int(v) for v in b) for b in result.boxes.xyxy.tolist()]
        cv2 = _opencv()

        if self._detector is None:
            path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
            detector = cv2.CascadeClassifier(path)
            if detector.empty():
                raise FaceSetupError(NO_DETECTOR)
            self._detector = detector
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        found = self._detector.detectMultiScale(gray, 1.1, 5, minSize=(60, 60))
        return [(int(x), int(y), int(x + w), int(y + h)) for x, y, w, h in found]

    def detect(self, image: np.ndarray) -> np.ndarray | None:
        """Crop of the largest face in the image, or None if there is no face."""
        box = largest(self._boxes(image))
        if box is None:
            return None
        x1, y1, x2, y2 = widen(box, image.shape, config.FACE_MARGIN)
        return image[y1:y2, x1:x2]

    def crop(self, data: bytes) -> np.ndarray:
        """Decode a photo and return its face crop; AuthError if there is no face."""
        face = self.detect(decode_image(data))
        if face is None or face.size == 0:
            raise AuthError(NO_FACE)
        return face

    # --- Classification -------------------------------------------------------

    def _load_classifier(self):
        weights = self.models_dir / CLASSIFIER_WEIGHTS
        if not weights.exists():
            raise AuthError(NO_MODEL)
        mtime = weights.stat().st_mtime
        if self._classifier is None or mtime != self._classifier_mtime:
            try:
                from ultralytics import YOLO
            except ImportError as error:
                raise AuthError("Face login needs the ultralytics package") from error
            self._classifier = YOLO(str(weights))
            self._classifier_mtime = mtime
        return self._classifier

    def classify(self, face: np.ndarray) -> tuple[str | None, float]:
        """(user_id, confidence) for a face crop; user_id None for a stranger."""
        result = self._load_classifier().predict(
            face, imgsz=config.FACE_IMAGE_SIZE, verbose=False
        )[0]
        label = result.names[int(result.probs.top1)]
        confidence = float(result.probs.top1conf)
        return (None if label == config.UNKNOWN_LABEL else label), confidence

    def predict(self, data: bytes) -> tuple[str | None, float]:
        """Photo bytes to (user_id, confidence). AuthError if there is no face."""
        return self.classify(self.crop(data))
