"""AuthService: face/voice login and registration (UC-01, UC-13; report 4.1).

Pages call login() and register(); both raise AuthError with a message to show.
Session handling (who is logged in) lives in core/session.py.
"""

from __future__ import annotations

from collections.abc import Sequence

from core import config
from core import models as m
from core.auth import AuthError, TrainingError
from core.auth.face import FaceRecognizer, FaceSetupError
from core.auth.trainer import Trainer
from core.auth.voice import VoiceRecognizer, VoiceSetupError, clip_features
from core.store import Store

NOT_RECOGNISED = "Not recognised"
MISMATCH = "Login rejected: face and voice belong to different people"
SUSPENDED = "Your account is suspended; ask the SU to reopen it"
NOTHING_GIVEN = "Give a face photo, a voice clip, or both"
ID_TAKEN = "Rejected: that user id is not valid or is already in use"
NAME_NEEDED = "Please enter your name"
RECAPTURE = "Please recapture: {kind} needs {need} usable samples, got {got}"
NOT_CREATED = "Error: the models could not be retrained, so the account was not created"

Result = tuple[str | None, float]  # (user_id or None for a stranger, confidence)


def decide_login(face: Result | None, voice: Result | None) -> str:
    """Pure login rule: the user id both checks agree on, or AuthError.

    Each given check must name a user with confidence >= its threshold, and if both
    are given they must name the same user.
    """
    if face is None and voice is None:
        raise AuthError(NOTHING_GIVEN)
    found = []
    for result, threshold in (
        (face, config.FACE_THRESHOLD),
        (voice, config.VOICE_THRESHOLD),
    ):
        if result is None:
            continue
        user_id, confidence = result
        if user_id is None or confidence < threshold:
            raise AuthError(NOT_RECOGNISED)
        found.append(user_id)
    if len(set(found)) > 1:
        raise AuthError(MISMATCH)
    return found[0]


def image_extension(data: bytes) -> str:
    return "png" if data[:8] == b"\x89PNG\r\n\x1a\n" else "jpg"


def audio_extension(data: bytes) -> str:
    """File extension from the first bytes (st.audio_input gives wav)."""
    if data[:4] == b"OggS":
        return "ogg"
    if data[:4] == b"\x1aE\xdf\xa3":
        return "webm"
    if data[4:8] == b"ftyp":
        return "m4a"
    if data[:3] == b"ID3" or data[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"):
        return "mp3"
    return "wav"


class AuthService:
    def __init__(
        self,
        store: Store,
        face: FaceRecognizer | None = None,
        voice: VoiceRecognizer | None = None,
        trainer: Trainer | None = None,
    ) -> None:
        self.store = store
        self.face = face or FaceRecognizer()
        self.voice = voice or VoiceRecognizer()
        self.trainer = trainer or Trainer(store, face=self.face)

    # --- Login (UC-01) --------------------------------------------------------

    def login(self, face: bytes | None = None, voice: bytes | None = None) -> m.User:
        """The user identified by a face photo and/or voice clip, or AuthError."""
        face_result = self.face.predict(face) if face else None
        voice_result = self.voice.predict(voice) if voice else None
        user_id = decide_login(face_result, voice_result)
        user = self.store.get_user(user_id)
        if user is None:
            raise AuthError(NOT_RECOGNISED)
        if isinstance(user, m.RegisteredCustomer) and user.is_suspended():
            raise AuthError(SUSPENDED)
        return user

    # --- Registration (UC-13) -------------------------------------------------

    def usable_faces(self, photos: Sequence[bytes]) -> list[bytes]:
        """The photos in which a face is found."""
        usable = []
        for photo in photos:
            try:
                self.face.crop(photo)
            except FaceSetupError:
                raise
            except AuthError:
                continue
            usable.append(photo)
        return usable

    @staticmethod
    def usable_clips(clips: Sequence[bytes]) -> list[bytes]:
        """The clips that are not silent or too short."""
        usable = []
        for clip in clips:
            try:
                clip_features(clip)
            except VoiceSetupError:
                raise
            except AuthError:
                continue
            usable.append(clip)
        return usable

    def check_samples(
        self, faces: Sequence[bytes], voices: Sequence[bytes]
    ) -> dict[str, list[tuple[bytes, str]]]:
        """Usable samples ready for Store.save_samples, or AuthError to recapture.

        At least one kind must be given, and each kind given needs N usable samples.
        """
        if not faces and not voices:
            raise AuthError(NOTHING_GIVEN)
        samples: dict[str, list[tuple[bytes, str]]] = {}
        if faces:
            good = self.usable_faces(faces)
            if len(good) < config.N:
                raise AuthError(
                    RECAPTURE.format(kind="face", need=config.N, got=len(good))
                )
            samples[m.FACE] = [(p, image_extension(p)) for p in good]
        if voices:
            good = self.usable_clips(voices)
            if len(good) < config.N:
                raise AuthError(
                    RECAPTURE.format(kind="voice", need=config.N, got=len(good))
                )
            samples[m.VOICE] = [(c, audio_extension(c)) for c in good]
        return samples

    def register(
        self,
        name: str,
        user_id: str,
        faces: Sequence[bytes] = (),
        voices: Sequence[bytes] = (),
    ) -> m.User:
        """Create an RC account from N face photos and/or voice clips.

        Samples are saved, the models retrained, then the account created. If
        retraining fails the samples are removed and no account is created.
        """
        name = name.strip()
        user_id = user_id.strip()
        if not name:
            raise AuthError(NAME_NEEDED)
        if not self.store.uid_unused(user_id):
            raise AuthError(ID_TAKEN)
        samples = self.check_samples(faces, voices)
        self.store.save_samples(user_id, samples)
        try:
            self.trainer.retrain(samples.keys())
        except TrainingError as error:
            self.store.remove_samples(user_id)
            raise AuthError(f"{NOT_CREATED} ({error})") from error
        return self.store.create_user(user_id, name, m.RC, 0.0, 0, 0)

    def enroll(
        self, user_id: str, faces: Sequence[bytes] = (), voices: Sequence[bytes] = ()
    ) -> list[m.BiometricSample]:
        """Add samples for an existing account (setup for the seeded accounts).

        Does not retrain: call Trainer.retrain() once everyone is enrolled.
        """
        if self.store.get_user(user_id) is None:
            raise AuthError(f"No such user: {user_id}")
        samples = self.check_samples(faces, voices)
        return self.store.save_samples(user_id, samples)
