"""Smoke tests for the Login and Register pages (UC-01, UC-13).

AppTest cannot drive the camera and microphone widgets, so tests seed samples
in session state or replace the widget with a simulated capture.
"""

import sys
from io import BytesIO
from pathlib import Path

import cv2
import numpy as np
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from core import config
from core import models as m
from core.auth import AuthError
from core.auth.service import AuthService
from core.store import Store

ROOT = Path(__file__).resolve().parent.parent
PHOTO = cv2.imencode(".jpg", np.full((8, 8, 3), 255, np.uint8))[1].tobytes()
LOGIN, REGISTER = "pages/7_Login.py", "pages/8_Register.py"


@pytest.fixture(autouse=True)
def shop(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(config, "MODELS_DIR", tmp_path / "models")
    monkeypatch.setattr(config, "DEV_MODE", False)
    store = Store()
    store.create_user("su1", "Boss", role=m.SU)
    store.create_user("rc1", "Ann")
    st.cache_resource.clear()
    yield store
    st.cache_resource.clear()


def run(page: str, **state) -> AppTest:
    """Start the real app (for its navigation), then open one page."""
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30)
    for key, value in state.items():
        app.session_state[key] = value
    return app.run().switch_page(page).run()


def button(app: AppTest, label: str):
    return next(b for b in app.button if b.label == label)


# --- Login ----------------------------------------------------------------------


def test_visitor_sees_login_disabled_until_a_sample_is_given():
    app = run(LOGIN)
    assert not app.exception
    assert button(app, "Log in").disabled


def test_logged_in_user_sees_who_they_are_and_can_log_out():
    app = run(LOGIN, user_id="rc1")
    assert "Ann" in app.success[0].value
    button(app, "Log out").click().run()
    assert "user_id" not in app.session_state


# --- Register -------------------------------------------------------------------


def test_logged_in_user_cannot_register():
    app = run(REGISTER, user_id="su1")
    assert "Log out first" in app.info[0].value


def test_register_waits_for_enough_samples():
    app = run(REGISTER, register_faces=[PHOTO] * (config.N - 1))
    assert button(app, "Register").disabled


def test_register_shows_setup_warning_when_opencv_is_missing(monkeypatch):
    captures = iter([BytesIO(PHOTO)])
    monkeypatch.setattr(
        st, "camera_input", lambda *args, **kwargs: next(captures, None)
    )
    monkeypatch.setitem(sys.modules, "cv2", None)

    app = run(REGISTER)

    assert not app.exception
    assert "Face photos need OpenCV" in app.warning[0].value
    assert "pip install -r requirements.txt" in app.warning[0].value
    assert app.session_state["register_faces"] == []


@pytest.mark.parametrize(("face_count", "voice_count"), [(3, 2), (2, 3)])
def test_register_creates_account_and_says_so(monkeypatch, face_count, voice_count):
    calls = {}

    def register(self, name, user_id, faces=(), voices=()):
        calls.update(name=name, user_id=user_id, faces=len(faces), voices=len(voices))
        return self.store.create_user(user_id, name)

    monkeypatch.setattr(AuthService, "register", register)
    app = run(
        REGISTER,
        register_faces=[PHOTO] * face_count,
        register_voices=[b"y"] * voice_count,
    )
    app.text_input[0].input("New Person")
    app.text_input[1].input("new1")
    button(app, "Register").click().run()
    assert calls == {
        "name": "New Person",
        "user_id": "new1",
        "faces": 3 if face_count == 3 else 0,
        "voices": 3 if voice_count == 3 else 0,
    }
    assert "you can now log in" in app.success[0].value
    assert "register_faces" not in app.session_state  # cleared for the next person


def test_register_shows_the_refusal(monkeypatch):
    def register(self, *args, **kwargs):
        raise AuthError("Rejected: that user id is not valid or is already in use")

    monkeypatch.setattr(AuthService, "register", register)
    app = run(REGISTER, register_faces=[PHOTO] * config.N)
    app.text_input[0].input("Ann Again")
    app.text_input[1].input("rc1")
    button(app, "Register").click().run()
    assert "already in use" in app.error[0].value
    assert len(app.session_state["register_faces"]) == config.N  # kept for a retry
