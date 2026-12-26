"""Reports: a project's numbers from the database, with an AI-written summary of them.

The numbers always come from the database. If the AI service is unavailable, the report still
shows them and explains why the written summary is missing.
"""

from typing import Any

import streamlit as st
from streamlit.delta_generator import DeltaGenerator

from ui import session, views, widgets
from ui.api_client import ApiError

REPORT_KEY = "project_report"
Row = dict[str, Any]


def _numbers(metrics: Row) -> None:
    st.progress(metrics["completion_pct"] / 100, text=f"{metrics['completion_pct']:.0f}% complete")
    figures = {
        "Tasks": metrics["total"],
        "To do": metrics["todo"],
        "In progress": metrics["in_progress"],
        "Blocked": metrics["blocked"],
        "Overdue": metrics["overdue"],
        "Due soon": metrics["due_soon"],
    }
    widgets.figures(figures)


def _task_lists(metrics: Row, names: dict[int, str]) -> None:
    lists = {
        "Blocked": metrics["blocked_tasks"],
        "Overdue": metrics["overdue_tasks"],
        "Due soon": metrics["due_soon_tasks"],
    }
    tabs = st.tabs([f"{heading} ({len(tasks)})" for heading, tasks in lists.items()])
    for tab, tasks in zip(tabs, lists.values(), strict=True):
        with tab:
            if tasks:
                st.dataframe(
                    views.task_summary_rows(tasks, names), hide_index=True, use_container_width=True
                )
            else:
                st.caption("None.")


def _report(project: Row, report: Row) -> None:
    generated_col, download_col = st.columns([4, 1], vertical_alignment="center")
    generated_col.caption(f"Generated {views.timestamp(report['generated_at'])}")
    download_col.download_button(
        "Download",
        views.report_markdown(project["name"], report),
        icon=":material/download:",
        file_name=f"{project['name']} report.md",
        mime="text/markdown",
        use_container_width=True,
    )
    _numbers(report["metrics"])
    st.markdown("### Summary")
    if report["narrative"]:
        st.markdown(views.plain_dollars(report["narrative"]))
    else:
        st.warning(f"No written summary this time: {report['narrative_error']}")
    names = views.names_by_id(session.client().list_members(project["id"]))
    st.markdown("### Tasks to watch")
    _task_lists(report["metrics"], names)


def _reports_page(project: Row, action: DeltaGenerator) -> None:
    if widgets.main_button(action, "Generate report", ":material/auto_awesome:"):
        with st.spinner("Writing the report…"):
            st.session_state[REPORT_KEY] = session.client().project_report(project["id"])
    report = st.session_state.get(REPORT_KEY)
    if report is None or report["metrics"]["project_id"] != project["id"]:
        st.info("Generate a report to see this project's status and a written summary.")
        return
    _report(project, report)


action = widgets.page_header("Reports", "A project's numbers, with a summary written by AI.")
try:
    project = widgets.project_picker(include_archived=True)
    if project is not None:
        _reports_page(project, action)
except ApiError as error:
    session.show_error(error)
