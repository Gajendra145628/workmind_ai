"""WorkMind Streamlit UI. Run from the repo root:  streamlit run ui/app.py"""

import sys
from pathlib import Path

# `streamlit run` puts ui/ (not the repo root) on sys.path; add the root so `ui.*` imports work.
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import streamlit as st  # noqa: E402

from ui import session, style, views  # noqa: E402
from ui.navigation import by_section, screens_for  # noqa: E402


def main() -> None:
    st.set_page_config(page_title="WorkMind AI", page_icon=":material/psychology:", layout="wide")
    style.apply()
    session.show_flash()
    session.refresh_user()
    user = session.current_user()
    if user is not None:
        _render_sidebar(user)
    pages = {
        section: [
            st.Page(screen.path, title=screen.title, icon=screen.icon, default=screen.default)
            for screen in screens
        ]
        for section, screens in by_section(screens_for(user)).items()
    }
    st.navigation(pages).run()


def _render_sidebar(user: dict) -> None:
    with st.sidebar:
        st.markdown(f"**{user['full_name']}** {views.role_pill(user['role'])}")
        st.caption(user["email"])
        if st.button("Sign out", icon=":material/logout:", use_container_width=True):
            session.sign_out()
            st.rerun()


main()
