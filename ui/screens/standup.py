"""Daily stand-up: draft it from your own activity, edit it, then save it.

The draft is only a starting point: nothing is saved until you press "Save stand-up".
Saving again on the same day replaces that day's stand-up.
"""

from typing import Any

import streamlit as st

from ui import session, views, widgets
from ui.api_client import ApiError

TEXT_KEY = "standup_text"
DRAFT_KEY = "standup_draft"
Row = dict[str, Any]


def _draft_button() -> None:
    if st.button("Draft today's stand-up", type="primary"):
        with st.spinner("Looking at your activity…"):
            draft = session.client().draft_standup()
        # Set before the text area is drawn, so it shows the new draft.
        st.session_state[TEXT_KEY] = draft["draft"]
        st.session_state[DRAFT_KEY] = draft
    draft = st.session_state.get(DRAFT_KEY)
    if draft is not None and not draft["ai_generated"]:
        st.info("The AI is unavailable, so this is a plain draft built from your activity.")


def _editor() -> None:
    with st.form("standup"):
        content = st.text_area(
            "Your stand-up",
            key=TEXT_KEY,
            height=280,
            placeholder="Draft it from your activity above, or write it yourself.",
        )
        saved = st.form_submit_button("Save stand-up")
    if saved and not content.strip():
        st.warning("Write something first.")
    elif saved:
        widgets.run_action(
            lambda: session.client().save_standup(content.strip()), "Stand-up saved."
        )


def _history(standups: list[Row]) -> None:
    st.subheader("Recent stand-ups")
    if not standups:
        st.caption("You haven't saved a stand-up yet.")
    for standup in standups:
        with st.expander(
            f"{standup['standup_date']} · saved {views.timestamp(standup['updated_at'])}"
        ):
            st.markdown(standup["content"])


st.title("🗓️ Stand-up")
st.caption("Built from yesterday's completed tasks and notes, and today's open work.")
try:
    _draft_button()
    _editor()
    _history(session.client().my_standups())
except ApiError as error:
    session.show_error(error)
