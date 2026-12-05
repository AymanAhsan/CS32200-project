"""Store assistant: ask about books, the store, or your own account (UC-05)."""

import streamlit as st

from core.chat.router import ROLE_NAMES, ChatRouter
from core.models import RC, SU, VC, VS
from core.session import current_user
from core.store import Store, StoreError

SUGGESTIONS = {
    VS: ["What are your store hours?", "Who wrote Pride and Prejudice?"],
    RC: ["What is my balance?", "How do I become a VIP?"],
    VC: ["What are my VIP perks?", "What did I order last?"],
    SU: ["What are total sales so far?", "Which books are on the to-order list?"],
}

st.title("Store assistant")
store = Store()
user = current_user(store)
role = user.role if user else VS
st.caption(
    f"Chatting as a {ROLE_NAMES[role]}. Answers about the store come from local "
    "store documents; everything runs on this computer."
)

history = st.session_state.setdefault("chat_history", {})
messages = history.setdefault(user.user_id if user else None, [])


def show(entry: dict) -> None:
    with st.chat_message(entry["role"]):
        st.markdown(entry["text"])
        if entry.get("label"):
            sources = entry.get("sources")
            st.caption(entry["label"] + (f" · {', '.join(sources)}" if sources else ""))
        if entry.get("notice"):
            st.warning(entry["notice"])


for entry in messages:
    show(entry)

question = st.chat_input("Ask about books, the store, or your account")
if not messages:
    columns = st.columns(len(SUGGESTIONS[role]))
    for column, suggestion in zip(columns, SUGGESTIONS[role]):
        if column.button(suggestion, use_container_width=True):
            question = suggestion

if question and question.strip():
    asked = {"role": "user", "text": question.strip()}
    messages.append(asked)
    show(asked)
    with st.spinner("Thinking..."):
        try:
            answer = ChatRouter(store).ask(user, question)
        except StoreError as error:
            answer = None
            st.error(f"The chat could not be saved: {error}")
    if answer is not None:
        reply = {
            "role": "assistant",
            "text": answer.text,
            "label": answer.label,
            "sources": answer.sources,
            "notice": answer.notice,
        }
        messages.append(reply)
        show(reply)

if messages and st.button("Clear conversation"):
    messages.clear()
    st.rerun()
