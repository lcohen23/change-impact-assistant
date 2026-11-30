"""Data structures shared by the components (SPEC Section 3)."""

from dataclasses import dataclass, field

# Allowed values (SPEC Sections 3, 5 and 7).
GROUPS = ("likely", "possibly")
ACTIONS = ("update", "retire")
KINDS = ("test", "uncovered", "added")
STATUSES = ("suggested", "accepted", "accepted with changed action", "rejected", "added by reviewer")
REMOVED_REASONS = ("ticket quote not found", "step quote not found", "unknown test ID")


@dataclass(frozen=True)
class Ticket:
    """The change ticket. Source for every ticket quote. Never changed after loading."""

    file_name: str
    text: str


@dataclass(frozen=True)
class TestCase:
    """One row of the test library. Source for every step quote. Never changed after loading.

    steps is the cell text: numbered steps separated by newlines.
    automation_file is "" for a manual test. It is never sent to the AI.
    """

    __test__ = False  # the name starts with "Test": stop pytest from collecting it as a test class

    id: str
    title: str
    steps: str
    automation_file: str


@dataclass
class Candidate:
    """One affected test as the AI returned it, before the evidence check."""

    test_id: str
    group: str  # one of GROUPS
    action: str  # one of ACTIONS
    reason: str
    ticket_quote: str
    step_quotes: list[str]


@dataclass
class UncoveredItem:
    """A part of the ticket that no test covers, as the AI returned it."""

    item_id: str  # "U1", "U2", ...
    ticket_quote: str


@dataclass
class ReviewItem:
    """One item the reviewer decides on. Created only by C4. Only C5 changes its status.

    title and automation_file are copied from the TestCase, never from the AI.
    Fields that do not apply to an item's kind stay empty.
    """

    item_id: str
    kind: str  # one of KINDS
    test_id: str = ""
    group: str = ""  # one of GROUPS
    action: str = ""  # one of ACTIONS
    reason: str = ""
    ticket_quote: str = ""
    step_quotes: list[str] = field(default_factory=list)
    title: str = ""
    automation_file: str = ""
    verified_step_count: int = 0
    status: str = "suggested"  # one of STATUSES
    final_action: str = ""  # one of ACTIONS


@dataclass
class RemovedItem:
    """An item the evidence check removed. Shown in review; exported only if the reviewer adds it."""

    item_id: str
    test_id: str  # "" for a removed uncovered item
    reason: str  # one of REMOVED_REASONS


@dataclass(frozen=True)
class LogEvent:
    """One line of the run log. fields holds IDs, statuses and counts only (NFR-10)."""

    time: str  # ISO 8601
    run_id: str
    event: str
    fields: dict[str, object]
