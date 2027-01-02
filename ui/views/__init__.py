"""Display helpers shared by screens, one module per topic. Pure functions, easy to test.

Screens use `views.<name>`; each helper lives in the module for its topic.
"""

from ui.views.assistant import (
    ACTION_PENDING,
    ACTION_STATUS_BADGES,
    NEW_CHAT,
    NEW_CHAT_LABEL,
    action_badge,
    source_label,
)
from ui.views.dates import (
    DAYS_PER_WEEK,
    EVENING,
    NOON,
    SAME_YEAR_DAYS,
    TIMEZONE_VARIABLE,
    day,
    friendly_day,
    friendly_moment,
    greeting,
    parse_date,
    timestamp,
    today,
)
from ui.views.documents import (
    BYTES_PER_KB,
    DOCUMENT_STATUS_BADGES,
    any_processing,
    document_facts,
    human_size,
)
from ui.views.meetings import (
    ACTION_ITEM_BADGES,
    ITEM_PROPOSED,
    action_item_rows,
    meeting_label,
    proposed_items,
    reviewed_items,
)
from ui.views.people import (
    PROJECT_ROLE_MANAGER,
    PROJECT_ROLE_MEMBER,
    PROJECT_ROLES,
    ROLE_ADMIN,
    ROLE_EMPLOYEE,
    ROLE_PROJECT_MANAGER,
    USER_ROLES,
    active_pill,
    deactivation_warning,
    first_name,
    names_by_id,
    people_count,
    project_roles_for,
    role_pill,
)
from ui.views.projects import (
    ARCHIVED_PROJECT,
    PROJECT_STATUSES,
    progress_text,
    project_dates,
    project_status_pill,
)
from ui.views.reports import report_markdown
from ui.views.tasks import (
    ALLOWED_TRANSITIONS,
    FINISHED,
    FORMER_MEMBER,
    LATER,
    NO_DUE_DATE,
    OVERDUE,
    PRIORITY_NAMES,
    STATUS_BLOCKED,
    STATUS_COMPLETED,
    TASK_STATUS_NAMES,
    THIS_WEEK,
    UNASSIGNED,
    by_status,
    by_urgency,
    day_summary,
    due_text,
    history_rows,
    matching,
    priority_name,
    priority_text,
    status_name,
    status_pill,
    task_due_text,
    task_facts,
    task_label,
    task_summary_rows,
)
from ui.views.text import CODE_SPAN, Row, by_id, changed_fields, humanize, plain_dollars, plural
