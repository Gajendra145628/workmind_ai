"""Daily stand-up: draft it from your own activity, edit it and save it.

The draft is only a starting point: nothing is saved until you press "Save stand-up".
Saving again on the same day replaces that day's stand-up.
"""

from typing import Any

import streamlit as st
from streamlit.delta_generator import DeltaGenerator

from ui import session, views, widgets
from ui.api_client import ApiError

TEXT_KEY = "standup_text"
DRAFT_KEY = "standup_draft"
Row = dict[str, Any]


def _draft_button(slot: DeltaGenerator) -> None:
    if widgets.main_button(slot, "Draft with AI", ":material/auto_awesome:"):
        with st.spinner("Looking at your activity…"):
            draft = session.client().draft_standup()
        # Set before the text area is drawn, so it shows the new draft.
        st.session_state[TEXT_KEY] = draft["draft"]
        st.session_state[DRAFT_KEY] = draft
    draft = st.session_state.get(DRAFT_KEY)
    if draft is not None and not draft["ai_generated"]:
        st.info("The AI is unavailable, so this is a plain draft built from your activity.")


def _start_from_saved(standups: list[Row]) -> None:
    """Show the unsaved draft, or today's saved stand-up, instead of an empty editor.

    Saving replaces today's stand-up, so an empty editor would hide what is about to be lost.
    """
    if TEXT_KEY in st.session_state:
        return
    today = views.today().isoformat()
    saved = [standup["content"] for standup in standups if standup["standup_date"] == today]
    draft = st.session_state.get(DRAFT_KEY)
    if draft is not None:
        st.session_state[TEXT_KEY] = draft["draft"]
    elif saved:
        st.session_state[TEXT_KEY] = saved[0]


def _save(content: str) -> None:
    session.client().save_standup(content)
    st.session_state.pop(DRAFT_KEY, None)


def _editor() -> None:
    content = st.text_area(
        "Your stand-up",
        key=TEXT_KEY,
        height=320,
        placeholder="Press “Draft with AI” to start from your activity, or write it yourself.",
    ).strip()
    if st.button("Save stand-up", type="primary", use_container_width=True):
        _save_if_written(content)


def _save_if_written(content: str) -> None:
    if content:
        widgets.run_action(lambda: _save(content), "Stand-up saved.")
    else:
        st.warning("Write something first.")


def _history(standups: list[Row]) -> None:
    st.markdown("### Recent stand-ups")
    if not standups:
        st.caption("You haven't saved a stand-up yet.")
    for standup in standups:
        with st.expander(
            f"{views.day(standup['standup_date'])} · saved {views.timestamp(standup['updated_at'])}"
        ):
            st.markdown(views.plain_dollars(standup["content"]))


action = widgets.page_header("Stand-up", "A short update to read aloud in your stand-up meeting.")
try:
    standups = session.client().my_standups()
    _draft_button(action)
    _start_from_saved(standups)
    editor_col, history_col = st.columns([3, 2], gap="large")
    with editor_col:
        _editor()
    with history_col:
        _history(standups)
except ApiError as error:
    session.show_error(error)
