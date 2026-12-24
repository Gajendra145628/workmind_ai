"""Chat with the WorkMind assistant about your tasks, projects and documents.

Answers can cite document sources. When the assistant proposes a change (a task status or a
progress note), it shows up as a card under the answer; nothing changes until you confirm it.
"""

from typing import Any

import streamlit as st

from ui import session, views, widgets
from ui.api_client import ApiError

CONVERSATION_KEY = "assistant_conversation"
# A widget's state can't be set after it is drawn, so a newly created conversation is queued
# here and selected at the start of the next run.
NEXT_CONVERSATION_KEY = "assistant_next_conversation"


USER_ROLE = "USER"
EXAMPLES = (
    "- What are my overdue tasks?\n"
    "- How is the Apollo project doing?\n"
    "- What do our documents say about deployment?\n"
    "- Mark task 12 as in progress"
)


def _conversation_picker() -> int:
    """The selected conversation id, or NEW_CHAT. Most recently active conversations first."""
    if NEXT_CONVERSATION_KEY in st.session_state:
        st.session_state[CONVERSATION_KEY] = st.session_state.pop(NEXT_CONVERSATION_KEY)
    conversations = session.client().list_conversations()
    titles = {views.NEW_CHAT: views.NEW_CHAT_LABEL, **{c["id"]: c["title"] for c in conversations}}
    with st.sidebar:
        st.divider()
        return st.selectbox(
            "Conversation",
            list(titles),
            format_func=titles.__getitem__,
            key=CONVERSATION_KEY,
        )


def _render_message(message: dict[str, Any]) -> None:
    with st.chat_message("user" if message["role"] == USER_ROLE else "assistant"):
        st.markdown(message["content"])
        _render_sources(message["sources"])
        for action in message["actions"]:
            _render_action(action)


def _render_sources(sources: list[dict[str, Any]]) -> None:
    if not sources:
        return
    with st.expander(f"Sources ({len(sources)})"):
        for source in sources:
            marker = "✅" if source["cited"] else "▫️"
            st.markdown(f"{marker} **{views.source_label(source)}**")
            st.caption(source["excerpt"])


def _render_action(action: dict[str, Any]) -> None:
    with st.container(border=True):
        st.markdown(f"**Proposed change:** {action['summary']}")
        if action["status"] != views.ACTION_PENDING:
            st.caption(views.action_badge(action))
            return
        confirm, reject = st.columns(2)
        if confirm.button("Confirm", key=f"confirm_{action['id']}", type="primary"):
            client = session.client()
            widgets.run_action(lambda: client.confirm_action(action["id"]), "Change applied.")
        if reject.button("Reject", key=f"reject_{action['id']}"):
            client = session.client()
            widgets.run_action(lambda: client.reject_action(action["id"]), "Change discarded.")


def _send(conversation_id: int, question: str) -> None:
    try:
        if conversation_id == views.NEW_CHAT:
            conversation_id = session.client().start_conversation()["id"]
            st.session_state[NEXT_CONVERSATION_KEY] = conversation_id
        with st.spinner("Thinking…"):
            session.client().send_message(conversation_id, question)
    except ApiError as error:
        session.show_error(error)
        return
    st.rerun()


st.title("💬 Assistant")
try:
    selected = _conversation_picker()
    messages = (
        [] if selected == views.NEW_CHAT else session.client().conversation_messages(selected)
    )
except ApiError as error:
    session.show_error(error)
    st.stop()

if not messages:
    st.caption("Ask about your tasks, projects and documents. For example:")
    st.markdown(EXAMPLES)
for message in messages:
    _render_message(message)

if question := st.chat_input("Ask the assistant…"):
    with st.chat_message("user"):
        st.markdown(question)
    _send(selected, question)
