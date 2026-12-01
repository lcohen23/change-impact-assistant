"""C5: terminal review of the checked items (SPEC Section 7, FR-07, NFR-04, NFR-05).

review() shows each item C4 kept and asks for one decision on it, then shows the removed list and
lets the reviewer add library tests. It is the only place a ReviewItem's status changes.

Input and output are parameters: read works like input() and write like print(), so tests can
script a session. Decisions and added tests are logged through the RunRecord (C7): IDs and
statuses only, never reasons or quotes (NFR-10).
"""

from collections.abc import Callable

from impact_check.evidence import EvidenceResult, added_item
from impact_check.models import ACTIONS, RemovedItem, ReviewItem, TestCase
from impact_check.run_record import RunRecord

TEST_CHOICES = ("accept", "reject", "change")
UNCOVERED_CHOICES = ("accept", "reject")  # an uncovered item has no action to change
OTHER_ACTION = {"update": "retire", "retire": "update"}
SHORTCUTS = {"a": "accept", "r": "reject", "c": "change", "q": "quit"}  # work alongside the full words


class ReviewQuit(Exception):
    """FR-07: the reviewer stopped the review (quit or end of input). Nothing is exported.
    The message names which. Ctrl+C is handled for the whole run in cli.main().
    """


def review(
    result: EvidenceResult,
    tests: list[TestCase],
    record: RunRecord,
    read: Callable[[str], str] = input,
    write: Callable[[str], None] = print,
) -> list[ReviewItem]:
    """FR-07, NFR-04: run the review (SPEC Section 7) and return the main list: test items, uncovered
    items, then added tests, each with exactly one final status. Raises ReviewQuit if the reviewer stops.
    """
    session = _Session(result.items, tests, record, read, write)
    if result.message:  # SPEC 6 rule 8: "No affected tests found"; the review still goes on
        write("")
        write(result.message)
    for item in result.items:  # C4 order: likely, possibly, uncovered
        write("")
        for line in item_lines(item):
            write(line)
        session.decide(item)
    write("")
    for line in removed_lines(result.removed, session.library):
        write(line)
    session.choose("Add a test or finish", ("finish",))  # loops until "finish"; add is handled inside
    return session.items


def _label(command: str) -> str:
    """How a prompt offers a command: with its one-letter form when it has one, e.g. "accept (a)"."""
    letters = [letter for letter, word in SHORTCUTS.items() if word == command]
    return f"{command} ({letters[0]})" if letters else command


def _one_line(text: str) -> str:
    """NFR-05: show a value on one line. Line breaks and runs of spaces become one space; nothing is cut."""
    return " ".join(text.split())


def item_lines(item: ReviewItem) -> list[str]:
    """NFR-05: the consecutive lines that show one item. First line: test ID, title, group, action and
    automation file; then the reason, the ticket quote, and each step quote on its own line.
    An uncovered item shows its ID and the ticket quote only. Reasons are shown in full, as the AI wrote them.
    """
    if item.kind == "uncovered":
        return [f"{item.item_id} | uncovered", f"Ticket quote: {_one_line(item.ticket_quote)}"]
    lines = [
        f"{item.test_id} | {_one_line(item.title)} | group: {item.group} | action: {item.action}"
        f" | automation: {_one_line(item.automation_file)}",
        f"Reason: {_one_line(item.reason)}",
        f"Ticket quote: {_one_line(item.ticket_quote)}",
    ]
    lines += [f"Step quote: {_one_line(quote)}" for quote in item.step_quotes]
    return lines


def removed_lines(removed: list[RemovedItem], library: dict[str, TestCase]) -> list[str]:
    """SPEC 7: the removed list, one line per item: test ID, the title if the ID is in the library,
    and the removal reason. The AI's reason and quotes for a removed item are not shown.
    """
    if not removed:
        return ["Removed by the evidence check: none"]
    lines = ["Removed by the evidence check:"]
    for item in removed:
        if item.item_id != item.test_id:
            # An uncovered item: its item_id is U1, U2, ... and it has no test ID (a test's item_id is its test ID).
            lines.append(f"{item.item_id} | uncovered | {item.reason}")
        else:
            test = library.get(item.test_id)
            title = _one_line(test.title) if test else "not in the library"
            lines.append(f"{_one_line(item.test_id) or '(empty ID)'} | {title} | {item.reason}")
    return lines


class _Session:
    """One review: the main list, the library, the run record, and where to read and write."""

    def __init__(self, items, tests, record, read, write) -> None:
        self.items: list[ReviewItem] = list(items)  # the main list; tests the reviewer adds are appended
        self.library = {test.id: test for test in tests}
        self.record: RunRecord = record
        self.read = read
        self.write = write

    def choose(self, question: str, choices: tuple[str, ...], allow_add: bool = True) -> str:
        """FR-07: ask until the reviewer types one of choices, and return it. "add <test id>" is
        handled here and the question is asked again. quit and end of input raise ReviewQuit at
        every prompt. Commands ignore case and surrounding spaces, and a, r, c, q stand for accept,
        reject, change, quit; test IDs keep their case.
        """
        options = [_label(choice) for choice in choices] + (["add <test id>"] if allow_add else [])
        options = " / ".join(options + [_label("quit")])
        prompt = f"{question} [{options}]: "
        while True:
            try:
                line = self.read(prompt)
            except EOFError:
                self.write("")  # the cursor is still on the prompt line
                raise ReviewQuit("end of input") from None
            command, _, rest = line.strip().partition(" ")
            command, rest = command.lower(), rest.strip()
            command = SHORTCUTS.get(command, command)  # "a" -> "accept", and so on
            if command == "quit" and not rest:
                raise ReviewQuit("quit")
            if command == "add" and allow_add:
                self.add(rest)
            elif command in choices and not rest:
                return command
            else:
                self.write(f"Type one of: {options}")

    def decide(self, item: ReviewItem) -> None:
        """FR-07: one decision on a suggested item. A test item takes accept, reject or change
        (accept with the other action); an uncovered item takes accept or reject.
        """
        choices = TEST_CHOICES if item.kind == "test" else UNCOVERED_CHOICES
        command = self.choose(f"Decision for {item.item_id}", choices)
        if command == "accept":
            self.set_status(item, "accepted", item.action)  # an uncovered item has no action: ""
        elif command == "reject":
            self.set_status(item, "rejected", "")
        else:  # change: update becomes retire, retire becomes update
            self.set_status(item, "accepted with changed action", OTHER_ACTION[item.action])

    def set_status(self, item: ReviewItem, status: str, final_action: str) -> None:
        """NFR-04 (SPEC 7): a suggested item moves once to accepted, accepted with changed action, or
        rejected. Decisions are final within a run: no other transition is allowed. Logs a decision event.
        """
        if item.status != "suggested":
            raise ValueError(f"{item.item_id} already has a decision: {item.status}")
        item.status = status
        item.final_action = final_action
        self.record.decision(item_id=item.item_id, status=status, final_action=final_action)
        self.write(f"{item.item_id}: {status}" + (f" (final action: {final_action})" if final_action else ""))

    def add(self, test_id: str) -> None:
        """FR-07 (SPEC 7): add a library test that is not already in the main list; otherwise refuse,
        and the caller asks again. The reviewer chooses the action; the item is "added by reviewer".
        """
        if not test_id:
            self.write("Type add followed by a test ID.")
            return
        test = self.library.get(test_id)
        if test is None:
            self.write(f"Cannot add {test_id}: it is not in the library.")
            return
        if any(item.test_id == test_id for item in self.items):
            self.write(f"Cannot add {test_id}: it is already in the list.")
            return
        action = self.choose(f"Action for {test_id}", ACTIONS, allow_add=False)
        item = added_item(test, action)  # C4 builds the item; it starts as "added by reviewer"
        self.items.append(item)
        self.record.added(test_id=item.test_id)
        self.record.decision(item_id=item.item_id, status=item.status, final_action=item.final_action)
        self.write(f"{item.item_id}: {item.status} (final action: {action})")
