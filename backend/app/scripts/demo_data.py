"""The content of the sample projects created by `seed_demo`. Dates are days from today.

All names, companies and figures are invented.
"""

from dataclasses import dataclass
from enum import StrEnum

from app.models.project import ProjectStatus
from app.models.task import TaskPriority as Priority
from app.models.task import TaskStatus as Status


class Part(StrEnum):
    """Who does the work; `seed_demo` decides which account plays each part."""

    ADMIN = "admin"
    LEAD = "lead"
    DEVELOPER = "developer"
    DESIGNER = "designer"
    TESTER = "tester"


@dataclass(frozen=True)
class TaskPlan:
    title: str
    assignee: Part | None
    status: Status
    priority: Priority
    due_in_days: int | None
    note: str | None = None  # why it is blocked, or what was reported when it was finished


@dataclass(frozen=True)
class UpdatePlan:
    author: Part
    days_ago: int
    content: str


@dataclass(frozen=True)
class ActionItemPlan:
    title: str
    owner: Part
    due_in_days: int | None
    evidence: str


@dataclass(frozen=True)
class MeetingPlan:
    """`{lead}`-style placeholders are replaced by the first names of the people involved."""

    title: str
    notes: str
    summary: str
    decisions: tuple[str, ...]
    risks: tuple[str, ...]
    open_questions: tuple[str, ...]
    action_items: tuple[ActionItemPlan, ...]


@dataclass(frozen=True)
class ProjectPlan:
    name: str
    description: str
    status: ProjectStatus
    starts_in_days: int
    ends_in_days: int
    members: tuple[Part, ...]
    tasks: tuple[TaskPlan, ...]
    updates: tuple[UpdatePlan, ...] = ()
    meetings: tuple[MeetingPlan, ...] = ()
    documents: tuple[tuple[str, str], ...] = ()  # (file name, text)


PORTAL_TASKS = (
    TaskPlan(
        "Set up the project repository",
        Part.DEVELOPER,
        Status.COMPLETED,
        Priority.MEDIUM,
        -12,
        "Repository, build and test pipeline are ready",
    ),
    TaskPlan(
        "Design the dashboard",
        Part.DESIGNER,
        Status.COMPLETED,
        Priority.HIGH,
        -6,
        "Final design approved by the client",
    ),
    TaskPlan(
        "Build the login page",
        Part.DEVELOPER,
        Status.COMPLETED,
        Priority.HIGH,
        -2,
        "Login works, including password reset",
    ),
    TaskPlan("Build the invoice list", Part.DEVELOPER, Status.IN_PROGRESS, Priority.HIGH, 2),
    TaskPlan(
        "Connect the payment provider",
        Part.DEVELOPER,
        Status.BLOCKED,
        Priority.URGENT,
        -1,
        "Waiting for the provider to send the test account",
    ),
    TaskPlan("Add invoice download as PDF", Part.DEVELOPER, Status.TODO, Priority.MEDIUM, 6),
    TaskPlan("Fix slow search on large accounts", Part.DEVELOPER, Status.TODO, Priority.LOW, 14),
    TaskPlan(
        "Design the empty and error states", Part.DESIGNER, Status.IN_PROGRESS, Priority.MEDIUM, 3
    ),
    TaskPlan("Write the login test cases", Part.TESTER, Status.IN_PROGRESS, Priority.MEDIUM, -2),
    TaskPlan("Test the portal on phones", Part.TESTER, Status.TODO, Priority.MEDIUM, 9),
    TaskPlan(
        "Agree the launch date with the client", Part.LEAD, Status.IN_PROGRESS, Priority.URGENT, 1
    ),
    TaskPlan("Prepare the training session", Part.LEAD, Status.TODO, Priority.MEDIUM, 12),
    TaskPlan("Approve the hosting budget", Part.ADMIN, Status.TODO, Priority.HIGH, -3),
    TaskPlan("Write the help page", None, Status.TODO, Priority.LOW, None),
)

APP_TASKS = (
    TaskPlan(
        "Choose the app framework",
        Part.LEAD,
        Status.COMPLETED,
        Priority.HIGH,
        -9,
        "Chose one shared code base for Android and iPhone",
    ),
    TaskPlan(
        "Build the order tracking screen", Part.DEVELOPER, Status.IN_PROGRESS, Priority.HIGH, 5
    ),
    TaskPlan("Add push notifications", Part.DEVELOPER, Status.TODO, Priority.MEDIUM, 11),
    TaskPlan(
        "Create the app store pictures",
        Part.DESIGNER,
        Status.BLOCKED,
        Priority.MEDIUM,
        4,
        "Need the final logo from marketing",
    ),
    TaskPlan("Find ten customers for the beta", Part.LEAD, Status.TODO, Priority.HIGH, 7),
    TaskPlan("Test on older phones", Part.TESTER, Status.TODO, Priority.LOW, 20),
)

OFFICE_TASKS = (
    TaskPlan("Compare three moving companies", Part.LEAD, Status.TODO, Priority.MEDIUM, 18),
    TaskPlan("List the desks and equipment to move", Part.TESTER, Status.TODO, Priority.LOW, 25),
    TaskPlan("Sign the new lease", Part.ADMIN, Status.TODO, Priority.HIGH, 10),
)

RELEASE_CHECKLIST = """# Release checklist

## Before a release
- All tests pass and a second developer has reviewed the change.
- The tester has signed off the release on the staging site.
- A database backup was made less than 24 hours ago.

## When we release
- Releases go out Tuesday to Thursday, between 10:00 and 15:00.
- Never release on a Friday or the day before a public holiday.

## Rolling back
- If more than 2 percent of requests fail, roll back immediately.
- The project lead decides on a rollback. If the lead is away, the developer on call decides.
"""

SUPPORT_POLICY = """# Customer support policy

## Response times
- Urgent problems: first answer within 1 hour, day and night.
- Normal questions: first answer within 8 working hours.

## Refunds
- Customers can ask for a refund within 30 days of the invoice date.
- Refunds above 500 dollars need approval from the project lead.

## Data
- Support staff never ask a customer for a password.
- Customer data is deleted 90 days after an account is closed.
"""

BETA_PLAN = """# Mobile app beta plan

- The beta runs for three weeks with ten customers.
- It covers login, order tracking and push notifications. Payments are not part of the beta.
- Feedback is collected every Friday in a short call.
- We launch to everyone when there are no open urgent bugs and at least 8 of the 10 customers
  say they would keep using the app.
"""

PORTAL_MEETING = MeetingPlan(
    title="Customer Portal weekly",
    notes=(
        "Present: {lead}, {developer}, {designer}, {tester}.\n"
        "The login page is finished. {developer} will finish the invoice list this week.\n"
        "The payment provider still has not sent the test account. {lead} will call them.\n"
        "{designer} will send the icons for the invoice page.\n"
        "{tester} will prepare a test plan for payments.\n"
        "We decided to launch without PDF download if it is not ready in time.\n"
        "Open question: do we need a second language at launch?"
    ),
    summary=(
        "The login page is finished and the invoice list is close. Payments are held up because "
        "the provider has not sent a test account. The team may launch without PDF download."
    ),
    decisions=("Launch without PDF download if it is not ready in time.",),
    risks=("Payments may be late because the provider's test account is missing.",),
    open_questions=("Do we need a second language at launch?",),
    action_items=(
        ActionItemPlan(
            "Call the payment provider about the test account",
            Part.LEAD,
            1,
            "The payment provider still has not sent the test account. {lead} will call them.",
        ),
        ActionItemPlan(
            "Send the icons for the invoice page",
            Part.DESIGNER,
            3,
            "{designer} will send the icons for the invoice page.",
        ),
        ActionItemPlan(
            "Prepare a test plan for payments",
            Part.TESTER,
            None,
            "{tester} will prepare a test plan for payments.",
        ),
    ),
)

TEAM = (Part.LEAD, Part.DEVELOPER, Part.DESIGNER, Part.TESTER)

PROJECTS = (
    ProjectPlan(
        name="Customer Portal",
        description="A website where customers see their orders, pay invoices and ask for help.",
        status=ProjectStatus.ACTIVE,
        starts_in_days=-21,
        ends_in_days=30,
        members=TEAM,
        tasks=PORTAL_TASKS,
        updates=(
            UpdatePlan(Part.DESIGNER, 4, "Client approved the dashboard design."),
            UpdatePlan(Part.DEVELOPER, 1, "Password reset emails are working."),
            UpdatePlan(Part.TESTER, 1, "Wrote 12 of the 20 login test cases."),
            UpdatePlan(Part.DEVELOPER, 0, "Invoice list shows real data; sorting is next."),
        ),
        meetings=(PORTAL_MEETING,),
        documents=(
            ("release-checklist.md", RELEASE_CHECKLIST),
            ("support-policy.md", SUPPORT_POLICY),
        ),
    ),
    ProjectPlan(
        name="Mobile App",
        description="Order tracking for Android and iPhone, starting with a small beta.",
        status=ProjectStatus.ACTIVE,
        starts_in_days=-10,
        ends_in_days=75,
        members=TEAM,
        tasks=APP_TASKS,
        updates=(UpdatePlan(Part.LEAD, 2, "Three customers agreed to join the beta."),),
        documents=(("beta-plan.md", BETA_PLAN),),
    ),
    ProjectPlan(
        name="Office Move",
        description="Move the team to the new office without losing a working day.",
        status=ProjectStatus.PLANNED,
        starts_in_days=7,
        ends_in_days=60,
        # The developer is left out, to show that people only see their own projects.
        members=(Part.LEAD, Part.TESTER),
        tasks=OFFICE_TASKS,
    ),
)
