"""The downloadable project report."""

from ui.views.text import Row


def report_markdown(project_name: str, report: Row) -> str:
    """The report as a Markdown file: the numbers first, then the narrative if there is one."""
    m = report["metrics"]
    lines = [
        f"# {project_name} status report ({m['as_of']})",
        "",
        f"- Tasks: {m['total']} ({m['completion_pct']}% complete)",
        f"- To do: {m['todo']} · In progress: {m['in_progress']} · Blocked: {m['blocked']}"
        f" · Completed: {m['completed']}",
        f"- Overdue: {m['overdue']} · Due soon: {m['due_soon']}",
    ]
    if report["narrative"]:
        lines += ["", report["narrative"]]
    return "\n".join(lines) + "\n"
