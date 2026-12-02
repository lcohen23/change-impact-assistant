"""C7: run ID, in-memory run state, and the JSON Lines run log (SPEC Section 9, I4).

There is one method per log event. Each takes exactly the fields SPEC Section 9
lists for that event, as keyword-only arguments, so any other field is a
TypeError. Fields with a fixed list of values are checked against that list.
Every test_id and item_id passes through _loggable_id(), so an ID the AI made up
cannot carry free text into the log.
The log holds IDs, statuses, file names and counts only: never ticket text,
steps, quotes, reasons, or credentials (NFR-10).
"""

import json
import re
import secrets
from datetime import datetime
from pathlib import Path

from impact_check.models import ACTIONS, GROUPS, REMOVED_REASONS, STATUSES, LogEvent, TestCase, Ticket

AI_STATUSES = ("ok", "error", "timeout", "schema_error")
OUTCOMES = ("exported", "failed", "quit")

# The counts in every run_ended (SPEC Section 9). Most are counted here as their events are logged;
# uncovered_suggested and exported_rows have no event of their own and are set with set_count().
COUNT_NAMES = (
    "tests_suggested",  # candidate events: test items that passed the evidence check
    "uncovered_suggested",  # uncovered items that passed the evidence check
    "removed",  # removed events
    "duplicates",  # duplicate events
    "accepted",  # decision events with status "accepted" (test and uncovered items)
    "accepted_changed",  # decision events with status "accepted with changed action"
    "rejected",  # decision events with status "rejected"
    "added",  # added events
    "exported_rows",  # data rows in the export (the header row is not counted)
)
_DECISION_COUNTS = {"accepted": "accepted", "accepted with changed action": "accepted_changed", "rejected": "rejected"}

INVALID_ID = "<invalid id>"
_ID_PATTERN = re.compile(r"[A-Za-z0-9._-]{1,32}")  # used with fullmatch: the whole ID must fit


def new_run_id() -> str:
    """Return a new run ID: the local start time plus 8 random hex digits."""
    return datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(4)


def log_path_for(out_path: Path) -> Path:
    """I4: the log sits next to the export as <export stem>.log.jsonl."""
    return out_path.with_name(out_path.stem + ".log.jsonl")


class LogWriteError(Exception):
    """I4: the run log could not be opened or written. The message names the log path."""


def _require(name: str, value: object, allowed: tuple) -> None:
    """NFR-10: refuse a value that is not on the SPEC's fixed list, so free text cannot reach the log."""
    if value not in allowed:
        raise ValueError(f"{name} must be one of {allowed}, got {value!r}")


def _loggable_id(value: str) -> str:
    """NFR-10: return an ID as it may appear in the log.

    An ID that matches ^[A-Za-z0-9._-]{1,32}$ is logged as written. "" stays "" (no ID, as on a
    removed uncovered item). Anything else becomes "<invalid id>", because an ID the AI made up
    may be free text. fullmatch is used instead of "$", which would also accept a trailing newline.
    """
    if value == "" or _ID_PATTERN.fullmatch(value):
        return value
    return INVALID_ID


class RunRecord:
    """C7: the state of one run, held in memory, and its run log."""

    def __init__(self, run_id: str, log_path: Path) -> None:
        self.run_id = run_id
        self.log_path = log_path
        self.ticket: Ticket | None = None
        self.tests: list[TestCase] = []
        self.log_started = False  # True once this run has written a log line
        self.ended = False  # True once run_ended is written
        self.log_failed = False  # True once a write to the log has failed
        self.counts = dict.fromkeys(COUNT_NAMES, 0)  # as far as the run has got

    def _append(self, event: str, fields: dict[str, object]) -> None:
        """NFR-08, NFR-10, I4: append one event to the run log as one JSON line.

        Raises LogWriteError, naming the log path, if the log cannot be opened or written.
        """
        entry = LogEvent(
            time=datetime.now().astimezone().isoformat(timespec="seconds"),  # ISO 8601 with UTC offset
            run_id=self.run_id,
            event=event,
            fields=fields,
        )
        line = json.dumps({"time": entry.time, "run_id": entry.run_id, "event": entry.event, **entry.fields})
        # NFR-08: the run log is the only file C7 opens, always in append mode ("a"),
        # so earlier lines are never changed. newline="\n" keeps one line per event on Windows too.
        try:
            with self.log_path.open("a", encoding="utf-8", newline="\n") as log:
                log.write(line + "\n")
        except OSError as error:
            self.log_failed = True  # so main() does not try to write run_ended to a broken log
            raise LogWriteError(f"cannot write the run log {self.log_path}: {error.strerror or error}") from None
        self.log_started = True

    def run_started(
        self, *, model: str, prompt_version: str, ticket_file: str, library_file: str, test_count: int
    ) -> None:
        """I4: log the start of a run: model, prompt version, input files and test count."""
        self._append(
            "run_started",
            {
                "model": model,
                "prompt_version": prompt_version,
                "ticket_file": ticket_file,
                "library_file": library_file,
                "test_count": test_count,
            },
        )

    def input_error(self, *, reason: str) -> None:
        """FR-02: log why the inputs were rejected. The reason names a rule, column, test ID or file, never content."""
        self._append("input_error", {"reason": reason})

    def ai_response(self, *, status: str, duration_s: float) -> None:
        """I4: log how the AI request ended and how long it took."""
        _require("status", status, AI_STATUSES)
        self._append("ai_response", {"status": status, "duration_s": duration_s})

    def candidate(self, *, test_id: str, group: str, action: str) -> None:
        """I4: log one affected test the AI suggested (no reason or quotes)."""
        _require("group", group, GROUPS)
        _require("action", action, ACTIONS)
        self._append("candidate", {"test_id": _loggable_id(test_id), "group": group, "action": action})
        self.counts["tests_suggested"] += 1

    def removed(self, *, item_id: str, test_id: str, reason: str) -> None:
        """I4: log an item the evidence check removed, with its fixed removal reason."""
        _require("reason", reason, REMOVED_REASONS)
        self._append(
            "removed", {"item_id": _loggable_id(item_id), "test_id": _loggable_id(test_id), "reason": reason}
        )
        self.counts["removed"] += 1

    def duplicate(self, *, test_id: str) -> None:
        """I4: log a test ID the AI returned more than once (SPEC Section 6, rule 5)."""
        self._append("duplicate", {"test_id": _loggable_id(test_id)})
        self.counts["duplicates"] += 1

    def decision(self, *, item_id: str, status: str, final_action: str) -> None:
        """I4: log a reviewer decision. final_action is "" where no action applies."""
        _require("status", status, STATUSES)
        _require("final_action", final_action, ACTIONS + ("",))
        self._append(
            "decision", {"item_id": _loggable_id(item_id), "status": status, "final_action": final_action}
        )
        if status in _DECISION_COUNTS:  # "added by reviewer" is counted by added()
            self.counts[_DECISION_COUNTS[status]] += 1

    def added(self, *, test_id: str) -> None:
        """I4: log a test the reviewer added."""
        self._append("added", {"test_id": _loggable_id(test_id)})
        self.counts["added"] += 1

    def set_count(self, name: str, value: int) -> None:
        """SPEC 9: set a count that has no log event of its own (uncovered_suggested, exported_rows)."""
        _require("count name", name, COUNT_NAMES)
        if type(value) is not int or value < 0:
            raise ValueError(f"{name} must be a whole number, got {value!r}")
        self.counts[name] = value

    def run_ended(self, *, outcome: str) -> None:
        """I4, NFR-10, SPEC 9: log the end of the run with every count, as far as the run got.
        The counts are whole numbers kept by this record, never values passed in.
        """
        _require("outcome", outcome, OUTCOMES)
        self._append("run_ended", {"outcome": outcome, "counts": dict(self.counts)})
        self.ended = True
