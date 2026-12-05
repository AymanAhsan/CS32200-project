"""Log in by face, voice or both (UC-01), and log out."""

import streamlit as st

from core.auth import AuthError
from core.auth.service import AuthService
from core.models import RC, SU, VC
from core.session import current_user
from core.store import Store

ROLE_NAMES = {RC: "registered customer", VC: "VIP customer", SU: "store manager"}


@st.cache_resource
def auth_service() -> AuthService:
    """One service per app run, so the face and voice models load only once."""
    return AuthService(Store())


def go_home() -> None:
    home = st.session_state.get("_home_page")
    st.switch_page(home if home is not None else "app.py")


st.title("Log in")
store = Store()
user = current_user(store)

if user is not None:
    st.success(f"Logged in as **{user.name}** ({ROLE_NAMES[user.role]}).")
    if st.button("Log out", type="primary"):
        st.session_state.pop("user_id", None)
        st.session_state["access_message"] = "You have logged out."
        go_home()
    st.stop()

st.write(
    "Use your face, your voice, or both. If you give both, they must belong "
    "to the same account."
)
face_column, voice_column = st.columns(2)
with face_column:
    photo = st.camera_input("Face")
with voice_column:
    clip = st.audio_input("Voice: say a short sentence (2–3 seconds)")

if st.button("Log in", type="primary", disabled=photo is None and clip is None):
    face = photo.getvalue() if photo is not None else None
    voice = clip.getvalue() if clip is not None else None
    try:
        with st.spinner("Checking…"):
            user = auth_service().login(face=face, voice=voice)
    except AuthError as error:
        st.error(str(error))
    # SR-6.1: a broken camera or model shows a message instead of crashing the app.
    except Exception as error:  # noqa: BLE001
        st.error(f"Login is unavailable right now: {error}")
    else:
        st.session_state["user_id"] = user.user_id
        go_home()

st.page_link("pages/8_Register.py", label="New here? Register")
