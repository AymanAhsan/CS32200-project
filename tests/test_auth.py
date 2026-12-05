"""Login and registration (UC-01, UC-13). YOLO is replaced by fakes; voice is real."""

import io
import re
from pathlib import Path

import numpy as np
import pytest
import soundfile

from core import config
from core import models as m
from core.auth import AuthError, TrainingError, face, voice
from core.auth.face import FaceRecognizer
from core.auth.service import (
    ID_TAKEN,
    MISMATCH,
    NOT_RECOGNISED,
    NOTHING_GIVEN,
    SUSPENDED,
    AuthService,
    audio_extension,
    decide_login,
)
from core.auth.trainer import Trainer, split
from core.auth.voice import VoiceRecognizer
from core.store import Store

RATE = config.VOICE_SAMPLE_RATE

# --- Helpers ------------------------------------------------------------------


def wav(samples: np.ndarray) -> bytes:
    buffer = io.BytesIO()
    soundfile.write(buffer, samples.astype(np.float32), RATE, format="WAV")
    return buffer.getvalue()


def speaker(pitch: float, seed: int, seconds: float = 1.5) -> bytes:
    """A synthetic 'voice': harmonics of a pitch with some jitter and noise."""
    rng = np.random.default_rng(seed)
    t = np.arange(int(seconds * RATE)) / RATE
    f0 = pitch * (1 + rng.normal(0, 0.02))
    signal = sum(np.sin(2 * np.pi * f0 * k * t) / k for k in range(1, 6))
    signal = signal + rng.normal(0, 0.05, t.size)
    return wav(0.3 * signal / np.abs(signal).max())


def silence(seconds: float = 2.0) -> bytes:
    return wav(np.zeros(int(seconds * RATE)))


class FakeFace(FaceRecognizer):
    """Photos are b'face:<who>' (a face) or anything else (no face)."""

    def __init__(self, models_dir, answer=("rc1", 0.95)):
        super().__init__(models_dir)
        self.answer = answer

    def crop(self, data):
        if not data.startswith(b"face"):
            raise AuthError(face.NO_FACE)
        return np.full((40, 40, 3), sum(data) % 255, np.uint8)

    def classify(self, crop):
        return self.answer


class FakeVoice(VoiceRecognizer):
    def __init__(self, models_dir, answer=("rc1", 0.90)):
        super().__init__(models_dir)
        self.answer = answer

    def predict(self, data):
        return self.answer


def fake_fit(dataset, output):
    output.write_bytes(
        b"weights:" + ",".join(sorted(p.name for p in dataset.glob("train/*"))).encode()
    )


def failing_fit(dataset, output):
    raise TrainingError("boom")


PHOTOS = [b"face:%d" % i for i in range(config.N)]


@pytest.fixture
def store(tmp_path):
    store = Store(tmp_path / "data")
    store.create_user("su1", "Boss", role=m.SU)
    store.create_user("rc1", "Ann", balance=10)
    store.create_user("rc2", "Bob")
    return store


@pytest.fixture
def models_dir(tmp_path):
    return tmp_path / "models"


def service(
    store,
    models_dir,
    face_answer=("rc1", 0.95),
    voice_answer=("rc1", 0.9),
    fit=fake_fit,
):
    fake_face = FakeFace(models_dir, face_answer)
    trainer = Trainer(store, models_dir, face=fake_face, fit_face=fit)
    return AuthService(store, fake_face, FakeVoice(models_dir, voice_answer), trainer)


# --- decide_login (pure rule) --------------------------------------------------


def test_face_alone_at_threshold_logs_in():
    assert decide_login(("rc1", config.FACE_THRESHOLD), None) == "rc1"


def test_face_just_below_threshold_is_rejected():
    with pytest.raises(AuthError, match=NOT_RECOGNISED):
        decide_login(("rc1", config.FACE_THRESHOLD - 0.01), None)


def test_voice_alone_at_threshold_logs_in():
    assert decide_login(None, ("rc2", config.VOICE_THRESHOLD)) == "rc2"


def test_voice_just_below_threshold_is_rejected():
    with pytest.raises(AuthError, match=NOT_RECOGNISED):
        decide_login(None, ("rc2", config.VOICE_THRESHOLD - 0.01))


def test_both_agreeing_logs_in():
    assert decide_login(("vc1", 0.99), ("vc1", 0.99)) == "vc1"


def test_both_confident_but_different_people_is_rejected():
    with pytest.raises(AuthError, match=MISMATCH):
        decide_login(("rc1", 0.99), ("rc2", 0.99))


def test_both_given_and_one_weak_is_rejected():
    with pytest.raises(AuthError, match=NOT_RECOGNISED):
        decide_login(("rc1", 0.99), ("rc1", 0.1))


def test_stranger_class_is_rejected_even_when_confident():
    with pytest.raises(AuthError, match=NOT_RECOGNISED):
        decide_login((None, 0.99), None)


def test_nothing_given_is_rejected():
    with pytest.raises(AuthError, match=NOTHING_GIVEN):
        decide_login(None, None)


# --- AuthService.login ----------------------------------------------------------


def test_login_returns_the_user(store, models_dir):
    user = service(store, models_dir).login(face=b"face:x")
    assert (user.user_id, user.role) == ("rc1", m.RC)


def test_login_by_voice_only(store, models_dir):
    user = service(store, models_dir, voice_answer=("su1", 0.95)).login(voice=b"clip")
    assert user.role == m.SU


def test_suspended_account_cannot_log_in(store, models_dir):
    user = store.get_user("rc1")
    user.status, user.suspend_reason = m.SUSPENDED, m.BALANCE
    store.save_user(user)
    with pytest.raises(AuthError, match=SUSPENDED):
        service(store, models_dir).login(face=b"face:x")


def test_recognised_id_with_no_account_is_rejected(store, models_dir):
    with pytest.raises(AuthError, match=NOT_RECOGNISED):
        service(store, models_dir, face_answer=("ghost", 0.99)).login(face=b"face:x")


def test_photo_without_a_face_is_rejected(store, models_dir):
    with pytest.raises(AuthError, match=face.NO_FACE):
        service(store, models_dir).login(face=b"wall")


def test_login_without_any_sample_is_rejected(store, models_dir):
    with pytest.raises(AuthError, match=NOTHING_GIVEN):
        service(store, models_dir).login()


# --- FaceRecognizer (real detector, no YOLO needed) -----------------------------


def test_blank_photo_has_no_face(models_dir):
    import cv2

    _, jpg = cv2.imencode(".jpg", np.full((240, 320, 3), 200, np.uint8))
    with pytest.raises(AuthError, match=face.NO_FACE):
        FaceRecognizer(models_dir).predict(jpg.tobytes())


def test_unreadable_photo_is_rejected(models_dir):
    with pytest.raises(AuthError, match="not a readable image"):
        FaceRecognizer(models_dir).predict(b"not an image")


def test_face_login_without_trained_model_says_so(models_dir):
    with pytest.raises(AuthError, match=re.escape(face.NO_MODEL)):
        FaceRecognizer(models_dir).classify(np.zeros((10, 10, 3), np.uint8))


def test_widen_keeps_box_inside_image():
    assert face.widen((10, 10, 110, 110), (100, 100, 3), 0.2) == (0, 0, 100, 100)
    assert face.widen((40, 40, 60, 60), (100, 100, 3), 0.5) == (30, 30, 70, 70)


def test_largest_box_is_chosen():
    assert face.largest([(0, 0, 10, 10), (0, 0, 50, 20), (5, 5, 20, 20)]) == (
        0,
        0,
        50,
        20,
    )
    assert face.largest([]) is None


# --- Voice (real MFCC + SVM on synthetic speakers) ------------------------------


def test_silent_clip_is_rejected():
    with pytest.raises(AuthError, match=voice.NO_VOICE):
        voice.clip_features(silence())


def test_too_short_clip_is_rejected():
    with pytest.raises(AuthError, match=voice.NO_VOICE):
        voice.clip_features(speaker(150, 0, seconds=0.5))


def test_unreadable_clip_is_rejected():
    with pytest.raises(AuthError, match="not a readable audio clip"):
        voice.clip_features(b"not audio")


def test_features_have_fixed_length():
    short = voice.clip_features(speaker(150, 0, seconds=1.2))
    long = voice.clip_features(speaker(150, 1, seconds=3.0))
    assert short.shape == long.shape == (4 * config.VOICE_MFCC,)


def test_voice_training_needs_two_people():
    vectors = [voice.clip_features(speaker(120, i)) for i in range(3)]
    with pytest.raises(TrainingError, match="at least two people"):
        voice.train(vectors, ["rc1"] * 3)


def test_voice_login_without_trained_model_says_so(models_dir):
    with pytest.raises(AuthError, match=re.escape(voice.NO_MODEL)):
        VoiceRecognizer(models_dir).predict(speaker(120, 0))


def test_voice_model_tells_speakers_apart(store, models_dir):
    store.save_samples("rc1", {m.VOICE: [(speaker(110, i), "wav") for i in range(8)]})
    store.save_samples("rc2", {m.VOICE: [(speaker(260, i), "wav") for i in range(8)]})
    record = Trainer(store, models_dir).train_voice()
    assert record.model_id == "voice_classifier"
    assert len(record.trained_on) == 16
    recognizer = VoiceRecognizer(models_dir)
    assert recognizer.predict(speaker(110, 99))[0] == "rc1"
    assert recognizer.predict(speaker(260, 99))[0] == "rc2"


def test_stranger_voice_folder_is_a_class(store, models_dir):
    store.save_samples("rc1", {m.VOICE: [(speaker(110, i), "wav") for i in range(6)]})
    strangers = store.data_dir / "voices" / config.UNKNOWN_LABEL
    strangers.mkdir(parents=True)
    for i in range(6):
        (strangers / f"{i}.wav").write_bytes(speaker(400, i))
    Trainer(store, models_dir).train_voice()
    assert VoiceRecognizer(models_dir).predict(speaker(400, 50))[0] is None


# --- Trainer --------------------------------------------------------------------


def test_split_keeps_one_in_each_part():
    import random

    train, val = split(list(range(10)), 0.2, random.Random(0))
    assert (len(train), len(val)) == (8, 2) and set(train) | set(val) == set(range(10))
    assert split([1], 0.2, random.Random(0)) == ([1], [1])


def test_face_training_builds_dataset_and_records_model(store, models_dir):
    store.save_samples("rc1", {m.FACE: [(b"face:a%d" % i, "jpg") for i in range(5)]})
    store.save_samples("rc2", {m.FACE: [(b"face:b%d" % i, "jpg") for i in range(5)]})
    trainer = Trainer(store, models_dir, face=FakeFace(models_dir), fit_face=fake_fit)
    record = trainer.train_face()
    assert (models_dir / "face.pt").read_bytes() == b"weights:rc1,rc2"
    assert len(list((models_dir / "face_dataset" / "val" / "rc1").iterdir())) == 1
    assert min(record.trained_on) == "rc1:1"
    assert store.load("models")[0].version == "1"
    trainer.train_face()
    assert store.load("models")[0].version == "2"


def test_face_training_needs_two_people(store, models_dir):
    store.save_samples("rc1", {m.FACE: [(b"face:a%d" % i, "jpg") for i in range(5)]})
    trainer = Trainer(store, models_dir, face=FakeFace(models_dir), fit_face=fake_fit)
    with pytest.raises(TrainingError, match="at least two people"):
        trainer.train_face()


def test_failed_retrain_keeps_previous_models(store, models_dir):
    models_dir.mkdir()
    (models_dir / "face.pt").write_bytes(b"old face")
    store.save_samples("rc1", {m.FACE: [(b"face:a%d" % i, "jpg") for i in range(5)]})
    store.save_samples("rc2", {m.FACE: [(b"face:b%d" % i, "jpg") for i in range(5)]})
    trainer = Trainer(
        store, models_dir, face=FakeFace(models_dir), fit_face=failing_fit
    )
    with pytest.raises(TrainingError):
        trainer.retrain([m.FACE])
    assert (models_dir / "face.pt").read_bytes() == b"old face"
    assert not list(models_dir.glob("*.bak")) and not list(models_dir.glob("*.tmp"))


# --- AuthService.register -------------------------------------------------------


@pytest.fixture
def enrolled(store):
    """rc2 already has face photos, so training has two people."""
    store.save_samples(
        "rc2", {m.FACE: [(b"face:b%d" % i, "jpg") for i in range(config.N)]}
    )
    return store


def test_register_creates_fresh_rc(enrolled, models_dir):
    user = service(enrolled, models_dir).register("  New Person ", "new1", faces=PHOTOS)
    assert isinstance(user, m.RegisteredCustomer) and user.role == m.RC
    assert (user.name, user.balance, user.warnings, user.purchase_count) == (
        "New Person",
        0,
        0,
        0,
    )
    assert enrolled.get_user("new1") is not None
    assert len(list((enrolled.data_dir / "faces" / "new1").iterdir())) == config.N
    assert b"new1" in (models_dir / "face.pt").read_bytes()


def test_register_with_face_and_voice(enrolled, models_dir):
    enrolled.save_samples(
        "rc2", {m.VOICE: [(speaker(260, i), "wav") for i in range(config.N)]}
    )
    clips = [speaker(110, i) for i in range(config.N)]
    service(enrolled, models_dir).register("Vee", "new1", faces=PHOTOS, voices=clips)
    kinds = [s.kind for s in enrolled.load("samples") if s.user_id == "new1"]
    assert kinds.count(m.FACE) == kinds.count(m.VOICE) == config.N
    assert VoiceRecognizer(models_dir).predict(speaker(110, 77))[0] == "new1"


def test_register_rejects_used_id_ignoring_case(store, models_dir):
    with pytest.raises(AuthError, match=ID_TAKEN):
        service(store, models_dir).register("Ann Again", "RC1", faces=PHOTOS)


def test_register_rejects_bad_id(store, models_dir):
    with pytest.raises(AuthError, match=ID_TAKEN):
        service(store, models_dir).register("X", "bad id!", faces=PHOTOS)


def test_register_needs_a_name(store, models_dir):
    with pytest.raises(AuthError, match="name"):
        service(store, models_dir).register("   ", "new1", faces=PHOTOS)


def test_register_needs_some_samples(store, models_dir):
    with pytest.raises(AuthError, match=NOTHING_GIVEN):
        service(store, models_dir).register("X", "new1")


def test_one_unusable_photo_means_recapture(store, models_dir):
    photos = PHOTOS[:-1] + [b"blurry"]
    with pytest.raises(AuthError, match="recapture"):
        service(store, models_dir).register("X", "new1", faces=photos)
    assert store.get_user("new1") is None
    assert not (store.data_dir / "faces" / "new1").exists()


def test_extra_photos_cover_unusable_ones(enrolled, models_dir):
    photos = PHOTOS + [b"blurry"]
    service(enrolled, models_dir).register("X", "new1", faces=photos)
    assert len(list((enrolled.data_dir / "faces" / "new1").iterdir())) == config.N


def test_silent_clips_mean_recapture(store, models_dir):
    with pytest.raises(AuthError, match="voice needs"):
        service(store, models_dir).register("X", "new1", voices=[silence()] * config.N)


def test_failed_retrain_removes_samples_and_creates_no_account(enrolled, models_dir):
    with pytest.raises(AuthError, match="account was not created"):
        service(enrolled, models_dir, fit=failing_fit).register(
            "X", "new1", faces=PHOTOS
        )
    assert enrolled.get_user("new1") is None
    assert not (enrolled.data_dir / "faces" / "new1").exists()
    assert all(s.user_id != "new1" for s in enrolled.load("samples"))


def test_first_person_ever_cannot_train_alone(store, models_dir):
    with pytest.raises(AuthError, match="at least two people"):
        service(store, models_dir).register("X", "new1", faces=PHOTOS)
    assert store.get_user("new1") is None


def test_first_face_registration_requires_usable_reference_photos(store, models_dir):
    auth = service(store, models_dir, face_answer=("new1", 0.95))
    reference = store.data_dir / "faces" / config.UNKNOWN_LABEL
    reference.mkdir(parents=True)
    (reference / "folder.jpg").mkdir()
    (reference / "blank.jpg").write_bytes(b"wall")

    with pytest.raises(AuthError, match=r"Add clear JPG or PNG.*data/faces/_unknown/"):
        auth.register("X", "new1", faces=PHOTOS)
    assert store.get_user("new1") is None
    assert not store.load("samples")

    (reference / "person.jpg").write_bytes(b"face:reference")
    user = auth.register("X", "new1", faces=PHOTOS)
    assert (models_dir / "face.pt").read_bytes() == b"weights:_unknown,new1"
    assert auth.login(face=PHOTOS[0]) == user


# --- enroll (setup for seeded accounts) -----------------------------------------


def test_enroll_adds_samples_to_existing_account(store, models_dir):
    saved = service(store, models_dir).enroll("su1", faces=PHOTOS)
    assert len(saved) == config.N and all(s.user_id == "su1" for s in saved)


def test_enroll_unknown_account_is_rejected(store, models_dir):
    with pytest.raises(AuthError, match="No such user"):
        service(store, models_dir).enroll("nobody", faces=PHOTOS)


def test_audio_extension_is_sniffed():
    assert audio_extension(silence(0.1)) == "wav"
    assert audio_extension(b"OggS....") == "ogg"
    assert audio_extension(b"\x1aE\xdf\xa3....") == "webm"
    assert audio_extension(b"ID3....") == "mp3"


def test_real_face_is_found_and_cropped(models_dir):
    data = pytest.importorskip("skimage.data")
    import cv2

    photo = cv2.cvtColor(data.astronaut(), cv2.COLOR_RGB2BGR)
    _, jpg = cv2.imencode(".jpg", photo)
    crop = FaceRecognizer(models_dir).crop(jpg.tobytes())
    assert 50 < crop.shape[0] < photo.shape[0] and crop.shape[2] == 3


# --- Setup problems and housekeeping ---------------------------------------------


def test_missing_librosa_gives_a_setup_message(monkeypatch):
    import sys

    monkeypatch.setitem(sys.modules, "librosa", None)
    with pytest.raises(voice.VoiceSetupError, match="pip install -r requirements.txt"):
        voice.clip_features(speaker(150, 0))


def test_missing_librosa_is_reported_not_treated_as_a_bad_clip(
    store, models_dir, monkeypatch
):
    import sys

    monkeypatch.setitem(sys.modules, "librosa", None)
    with pytest.raises(voice.VoiceSetupError):
        service(store, models_dir).register(
            "X", "new1", voices=[speaker(110, 0)] * config.N
        )


def test_yolo_start_weights_go_in_the_models_folder(tmp_path, monkeypatch):
    import sys
    import types

    opened = []

    class FakeYOLO:
        def __init__(self, path):
            opened.append(path)

        def train(self, **kwargs):
            best = Path(kwargs["project"]) / "face" / "weights" / "best.pt"
            best.parent.mkdir(parents=True)
            best.write_bytes(b"trained")

    monkeypatch.setitem(
        sys.modules, "ultralytics", types.SimpleNamespace(YOLO=FakeYOLO)
    )
    from core.auth.trainer import START_WEIGHTS, fit_yolo

    output = tmp_path / "models" / "face.tmp"
    output.parent.mkdir()
    fit_yolo(tmp_path / "dataset", output)
    assert opened == [str(tmp_path / "models" / START_WEIGHTS)]
    assert output.read_bytes() == b"trained"


def test_stranger_samples_are_counted(store, models_dir):
    trainer = Trainer(store, models_dir)
    assert trainer.stranger_count(m.FACE) == 0
    folder = store.data_dir / "faces" / config.UNKNOWN_LABEL
    folder.mkdir(parents=True)
    (folder / "a.jpg").write_bytes(b"x")
    (folder / "b.png").write_bytes(b"x")
    (folder / "notes.txt").write_text("not a photo")
    (folder / "sub.jpg").mkdir()
    assert trainer.stranger_count(m.FACE) == 2
