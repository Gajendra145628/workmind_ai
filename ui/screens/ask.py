"""Ask questions about your documents. Answers cite numbered sources you can expand.

This is the first version of the assistant page; the LangGraph agent (tasks + documents)
will replace the single `ask` call later.
"""

from typing import Any

import streamlit as st

from ui import session, views
from ui.api_client import ApiError

HISTORY_KEY = "chat_history"
ALL_PROJECTS = {"id": None, "name": "All my projects"}


def _render_message(message: dict[str, Any]) -> None:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])
        sources = message.get("sources", [])
        if sources:
            with st.expander(f"Sources ({len(sources)})"):
                for source in sources:
                    marker = "✅" if source["cited"] else "▫️"
                    st.markdown(f"{marker} **{views.source_label(source)}**")
                    st.caption(source["excerpt"])


def _answer(question: str, project_id: int | None) -> dict[str, Any]:
    with st.spinner("Searching your documents…"):
        response = session.client().ask(question, project_id)
    return {"role": "assistant", "content": response["answer"], "sources": response["sources"]}


st.title("💬 Ask your documents")
history: list[dict[str, Any]] = st.session_state.setdefault(HISTORY_KEY, [])

try:
    projects = [ALL_PROJECTS, *session.client().list_projects()]
except ApiError as error:
    session.show_error(error)
    st.stop()

scope = st.selectbox("Search in", projects, format_func=lambda project: project["name"])
if history and st.button("Clear conversation"):
    history.clear()

for message in history:
    _render_message(message)

if question := st.chat_input("e.g. How do we deploy to production?"):
    user_message = {"role": "user", "content": question}
    history.append(user_message)
    _render_message(user_message)
    try:
        reply = _answer(question, scope["id"])
    except ApiError as error:
        session.show_error(error)
    else:
        history.append(reply)
        _render_message(reply)
