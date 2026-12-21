"""WorkMind Streamlit UI. Run from the repo root:  streamlit run ui/app.py"""

import sys
from pathlib import Path

# `streamlit run` puts ui/ (not the repo root) on sys.path; add the root so `ui.*` imports work.
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import streamlit as st  # noqa: E402

from ui import session  # noqa: E402
from ui.navigation import screens_for  # noqa: E402


def main() -> None:
    st.set_page_config(page_title="WorkMind AI", page_icon="🧠", layout="wide")
    session.show_flash()
    user = session.current_user()
    if user is not None:
        _render_sidebar(user)
    pages = [
        st.Page(screen.path, title=screen.title, icon=screen.icon, default=screen.default)
        for screen in screens_for(user)
    ]
    st.navigation(pages).run()


def _render_sidebar(user: dict) -> None:
    with st.sidebar:
        st.markdown(f"**{user['full_name']}**  \n{user['email']}")
        st.caption(user["role"].replace("_", " ").title())
        if st.button("Sign out", use_container_width=True):
            session.sign_out()
            st.rerun()


main()
