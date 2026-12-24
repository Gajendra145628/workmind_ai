"""Reports: a project's numbers from the database, with an AI-written summary of them.

The numbers always come from the database. If the AI service is unavailable, the report still
shows them and explains why the written summary is missing.
"""

from typing import Any

import streamlit as st

from ui import session, views, widgets
from ui.api_client import ApiError

REPORT_KEY = "project_report"
Row = dict[str, Any]


def _numbers(metrics: Row) -> None:
    st.progress(metrics["completion_pct"] / 100, text=f"{metrics['completion_pct']}% complete")
    columns = st.columns(6)
    for column, (label, field) in zip(
        columns,
        [
            ("Tasks", "total"),
            ("To do", "todo"),
            ("In progress", "in_progress"),
            ("Blocked", "blocked"),
            ("Overdue", "overdue"),
            ("Due soon", "due_soon"),
        ],
        strict=True,
    ):
        column.metric(label, metrics[field])


def _task_lists(metrics: Row, names: dict[int, str]) -> None:
    for heading, field in [
        ("Blocked", "blocked_tasks"),
        ("Overdue", "overdue_tasks"),
        ("Due soon", "due_soon_tasks"),
    ]:
        tasks = metrics[field]
        with st.expander(f"{heading} ({len(tasks)})"):
            if tasks:
                st.dataframe(views.task_summary_rows(tasks, names), hide_index=True)
            else:
                st.caption("None.")


def _report(project: Row, report: Row) -> None:
    st.caption(f"Generated {views.timestamp(report['generated_at'])}")
    _numbers(report["metrics"])
    st.markdown("#### Summary")
    if report["narrative"]:
        st.markdown(report["narrative"])
    else:
        st.warning(f"No written summary this time: {report['narrative_error']}")
    names = views.names_by_id(session.client().list_members(project["id"]))
    _task_lists(report["metrics"], names)
    st.download_button(
        "Download as Markdown",
        views.report_markdown(project["name"], report),
        file_name=f"{project['name']} report.md",
        mime="text/markdown",
    )


def _reports_page(project: Row) -> None:
    if st.button("Generate report", type="primary"):
        with st.spinner("Writing the report…"):
            st.session_state[REPORT_KEY] = session.client().project_report(project["id"])
    report = st.session_state.get(REPORT_KEY)
    if report is None or report["metrics"]["project_id"] != project["id"]:
        st.info("Generate a report to see this project's status and a written summary.")
        return
    _report(project, report)


st.title("📊 Reports")
try:
    project = widgets.project_picker(key="reports_project", include_archived=True)
    if project is not None:
        _reports_page(project)
except ApiError as error:
    session.show_error(error)
