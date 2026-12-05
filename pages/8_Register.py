"""Register a new customer account with face photos and/or voice clips (UC-13)."""

import streamlit as st

from core import config
from core.auth import AuthError
from core.auth.service import AuthService
from core.session import current_user
from core.store import Store

FACES, VOICES = "register_faces", "register_voices"


@st.cache_resource
def auth_service() -> AuthService:
    """One service per app run, so the face and voice models load only once."""
    return AuthService(Store())


def start_over() -> None:
    for key in (FACES, VOICES, "register_camera", "register_mic"):
        st.session_state.pop(key, None)


def add_sample(kind: str, data: bytes) -> None:
    """Keep a new capture if it is usable; otherwise say why it was skipped."""
    service = auth_service()
    try:
        if kind == FACES:
            usable = service.usable_faces([data])
            problem = "No face detected in that photo, try again."
        else:
            usable = service.usable_clips([data])
            problem = "No voice detected (silent or under 1 second), try again."
    except AuthError as error:
        st.session_state["register_problem"] = str(error)
        return
    if not usable:
        st.session_state["register_problem"] = problem
    elif len(st.session_state[kind]) < config.N:
        st.session_state[kind].append(data)


st.title("Register")
store = Store()
if current_user(store) is not None:
    st.info("You are logged in. Log out first to register a new account.")
    st.page_link("pages/7_Login.py", label="Go to log in / log out")
    st.stop()

done = st.session_state.pop("register_done", None)
if done:
    st.success(done)
    st.page_link("pages/7_Login.py", label="Log in now")
    st.stop()

st.session_state.setdefault(FACES, [])
st.session_state.setdefault(VOICES, [])
# A new widget key after each capture clears the camera and mic for the next one.
st.session_state.setdefault("register_camera", 0)
st.session_state.setdefault("register_mic", 0)

name = st.text_input("Name")
user_id = st.text_input("User id", help="Letters, numbers, - and _ (up to 32)")

st.write(
    f"Capture **{config.N} face photos** and/or **{config.N} voice clips**. "
    "Vary your angle and expression a little between photos, and say a "
    "different short sentence in each clip."
)
problem = st.session_state.pop("register_problem", None)
if problem:
    st.warning(problem)

faces, voices = st.session_state[FACES], st.session_state[VOICES]
face_column, voice_column = st.columns(2)
with face_column:
    st.subheader(f"Face photos: {len(faces)}/{config.N}")
    if len(faces) < config.N:
        photo = st.camera_input(
            "Take a photo", key=f"register_camera_{st.session_state['register_camera']}"
        )
        if photo is not None:
            add_sample(FACES, photo.getvalue())
            st.session_state["register_camera"] += 1
            st.rerun()
    if faces:
        st.image(faces, width=72)
with voice_column:
    st.subheader(f"Voice clips: {len(voices)}/{config.N}")
    if len(voices) < config.N:
        clip = st.audio_input(
            "Record a clip (2–3 seconds)",
            key=f"register_mic_{st.session_state['register_mic']}",
        )
        if clip is not None:
            add_sample(VOICES, clip.getvalue())
            st.session_state["register_mic"] += 1
            st.rerun()

ready = len(faces) >= config.N or len(voices) >= config.N
left, right = st.columns([1, 4])
if left.button("Start over", disabled=not (faces or voices)):
    start_over()
    st.rerun()
if right.button("Register", type="primary", disabled=not ready):
    try:
        with st.spinner("Training the face and voice models. This can take a minute…"):
            user = auth_service().register(
                name,
                user_id,
                faces=faces if len(faces) >= config.N else [],
                voices=voices if len(voices) >= config.N else [],
            )
    except AuthError as error:
        st.error(str(error))
    # SR-6.1: a training or storage failure shows a message instead of crashing.
    except Exception as error:  # noqa: BLE001
        st.error(f"Registration is unavailable right now: {error}")
    else:
        start_over()
        st.session_state["register_done"] = (
            f"Registered {user.name} as {user.user_id} - you can now log in."
        )
        st.rerun()
if not ready:
    st.caption(f"Register unlocks once you have {config.N} photos or {config.N} clips.")
