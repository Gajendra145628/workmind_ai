"""Chat with the WorkMind assistant about your tasks, projects and documents.

Answers can cite document sources. When the assistant proposes a change (a task status or a
progress note), it shows up as a card under the answer; nothing changes until you confirm it.
"""

from typing import Any

import streamlit as st
from streamlit.delta_generator import DeltaGenerator

from ui import session, views, widgets
from ui.api_client import ApiError

CONVERSATION_KEY = "assistant_conversation"
# A widget's state can't be set after it is drawn, so a newly created conversation is queued
# here and selected at the start of the next run.
NEXT_CONVERSATION_KEY = "assistant_next_conversation"
QUESTION_MAX_LENGTH = 4_000  # the API's limit
USER_ROLE = "USER"
EXAMPLES = (
    "What are my overdue tasks?",
    "What should I work on next?",
    "How are my projects doing?",
    "What do our documents cover?",
)
ADMIN_EXAMPLES = (
    "Who has the most open tasks?",
    "Which tasks are overdue, and who owns them?",
    "Which tasks have nobody assigned?",
    "How are all the projects doing?",
)


def _conversation_picker(slot: DeltaGenerator) -> int:
    """The selected conversation id, or NEW_CHAT. Most recently active conversations first."""
    if NEXT_CONVERSATION_KEY in st.session_state:
        st.session_state[CONVERSATION_KEY] = st.session_state.pop(NEXT_CONVERSATION_KEY)
    conversations = session.client().list_conversations()
    titles = {views.NEW_CHAT: views.NEW_CHAT_LABEL, **{c["id"]: c["title"] for c in conversations}}
    with slot:
        return widgets.remembered_select("Conversation", titles, CONVERSATION_KEY)


def _render_message(message: dict[str, Any]) -> None:
    with st.chat_message("user" if message["role"] == USER_ROLE else "assistant"):
        st.markdown(views.plain_dollars(message["content"]))
        _render_sources(message["sources"])
        for action in message["actions"]:
            _render_action(action)


def _render_sources(sources: list[dict[str, Any]]) -> None:
    if not sources:
        return
    with st.expander(f"Sources ({len(sources)})"):
        for source in sources:
            cited = " :green-background[Used in the answer]" if source["cited"] else ""
            st.markdown(f"**{views.source_label(source)}**{cited}")
            st.caption(views.plain_dollars(source["excerpt"]))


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


def _examples(user: dict[str, Any]) -> str | None:
    """The example question that was clicked, if any."""
    st.markdown("### What would you like to know?")
    clicked = None
    columns = st.columns(2)
    examples = ADMIN_EXAMPLES if user["role"] == views.ROLE_ADMIN else EXAMPLES
    for position, example in enumerate(examples):
        if columns[position % 2].button(example, use_container_width=True):
            clicked = example
    return clicked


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


title_col, chat_col = st.columns([3, 2], vertical_alignment="bottom")
title_col.title("Assistant")
title_col.caption(
    "Answers from your tasks, projects and documents. It asks before changing anything."
)
try:
    selected = _conversation_picker(chat_col)
    messages = (
        [] if selected == views.NEW_CHAT else session.client().conversation_messages(selected)
    )
except ApiError as error:
    session.show_error(error)
    st.stop()

example = None if messages else _examples(session.current_user())
for message in messages:
    _render_message(message)

if question := st.chat_input("Ask the assistant…", max_chars=QUESTION_MAX_LENGTH) or example:
    with st.chat_message("user"):
        st.markdown(views.plain_dollars(question))
    _send(selected, question)
