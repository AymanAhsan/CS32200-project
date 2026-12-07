"""Sidebar login status, logout, and the dev switcher's real-login option (UC-01)."""

from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from core import config
from core import models as m
from core.session import REAL_LOGIN, log_in
from core.store import Store

ROOT = Path(__file__).resolve().parent.parent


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


def run(**state) -> AppTest:
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30)
    for key, value in state.items():
        app.session_state[key] = value
    return app.run()


def sidebar_text(app: AppTest) -> str:
    parts = [e.value for e in app.sidebar.markdown] + [
        e.value for e in app.sidebar.caption
    ]
    return " ".join(str(p) for p in parts)


def sidebar_button(app: AppTest, label: str):
    return next(b for b in app.sidebar.button if b.label == label)


def test_visitor_sees_visitor_status_and_no_logout():
    app = run()
    assert not app.exception
    assert "Browsing as a visitor" in sidebar_text(app)
    assert not [b for b in app.sidebar.button if b.label == "Log out"]


def test_logged_in_customer_sees_name_and_role():
    app = run(user_id="rc1")
    text = sidebar_text(app)
    assert "Ann" in text and "Registered customer" in text


def test_store_manager_role_is_named():
    assert "Store manager" in sidebar_text(run(user_id="su1"))


def test_sidebar_logout_returns_to_visitor_on_home():
    app = run(user_id="rc1")
    sidebar_button(app, "Log out").click().run()
    assert "user_id" not in app.session_state
    assert "Browsing as a visitor" in sidebar_text(app)
    assert any("logged out" in w.value for w in app.warning)


def test_suspended_account_is_shown_as_visitor(shop):
    user = shop.get_user("rc1")
    user.status, user.suspend_reason = m.SUSPENDED, m.BALANCE
    shop.save_user(user)
    assert "Browsing as a visitor" in sidebar_text(run(user_id="rc1"))


# --- Dev mode: the switcher no longer hides a real login ------------------------


def test_dev_mode_defaults_to_real_login(monkeypatch):
    monkeypatch.setattr(config, "DEV_MODE", True)
    app = run(user_id="rc1")
    assert app.session_state["dev_user_id"] == REAL_LOGIN
    assert "Ann" in sidebar_text(app)


def test_dev_identity_still_overrides_when_chosen(monkeypatch):
    monkeypatch.setattr(config, "DEV_MODE", True)
    app = run(user_id="rc1", dev_user_id="su1")
    assert "Boss" in sidebar_text(app)


def test_successful_login_leaves_development_visitor_mode(monkeypatch):
    monkeypatch.setattr(config, "DEV_MODE", True)
    app = run(dev_user_id=m.VS)
    assert "Browsing as a visitor" in sidebar_text(app)

    with monkeypatch.context() as login_context:
        login_context.setattr(st, "session_state", app.session_state)
        log_in("rc1")
    app.run()

    assert not app.exception
    assert app.session_state["dev_user_id"] == REAL_LOGIN
    assert "Logged in as **Ann**" in sidebar_text(app)


def test_logout_in_dev_mode_resets_the_switcher(monkeypatch):
    monkeypatch.setattr(config, "DEV_MODE", True)
    app = run(dev_user_id="su1")
    sidebar_button(app, "Log out").click().run()
    assert app.session_state["dev_user_id"] == REAL_LOGIN
    assert "Browsing as a visitor" in sidebar_text(app)
