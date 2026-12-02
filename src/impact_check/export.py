"""C6: export gate and CSV export (SPEC Section 8, FR-08, I3, NFR-08).

export() refuses to start while any item is still "suggested", builds one row per accepted test
item, added test and accepted uncovered item, and writes the CSV. It asks before replacing an
existing file, asks for another path when a path cannot be used or written, and never leaves a
partial file. The run log stays where it is. Input and output are parameters (read works like
input(), write like print()), so tests can script the prompts.
"""

import csv
import tempfile
from collections.abc import Callable
from pathlib import Path

from impact_check.models import ReviewItem

COLUMNS = (
    "run_id", "type", "test_id", "title", "status", "action",
    "automation_file", "reason", "ticket_quote", "step_quotes",
)  # fmt: skip
STEP_QUOTE_SEPARATOR = " | "
ACCEPTED = ("accepted", "accepted with changed action")


class ExportGateError(Exception):
    """FR-08: an item has no decision yet. Nothing was written."""


class ExportQuit(Exception):
    """The reviewer quit at an export prompt (quit or end of input). Nothing was written.
    The message names which. Ctrl+C is handled for the whole run in cli.main().
    """


def check_gate(items: list[ReviewItem]) -> None:
    """FR-08: refuse to export while any item still has status "suggested"."""
    waiting = [item.item_id for item in items if item.status == "suggested"]
    if waiting:
        raise ExportGateError(f"no decision yet for: {', '.join(waiting)}")


def export_rows(items: list[ReviewItem], run_id: str) -> list[dict[str, str]]:
    """FR-08, I3: the export rows: accepted test items in review order, then added tests, then
    accepted uncovered items. A rejected item never appears. Fields that do not apply are empty.
    """
    rows = []
    for item in items:  # accepted test items, with the reason and quotes C4 checked (NFR-03)
        if item.kind == "test" and item.status in ACCEPTED:
            quotes = STEP_QUOTE_SEPARATOR.join(item.step_quotes)
            rows.append(_test_row(run_id, item, item.reason, item.ticket_quote, quotes))
    for item in items:  # added tests: NFR-03, no AI reason or quotes (any the AI gave failed the check)
        if item.kind == "added":
            rows.append(_test_row(run_id, item, "", "", ""))
    for item in items:  # accepted uncovered items: run_id, type, status and the ticket quote only
        if item.kind == "uncovered" and item.status == "accepted":
            uncovered = {"run_id": run_id, "type": "uncovered", "status": item.status, "ticket_quote": item.ticket_quote}
            rows.append(dict.fromkeys(COLUMNS, "") | uncovered)
    return rows


def _test_row(run_id: str, item: ReviewItem, reason: str, ticket_quote: str, step_quotes: str) -> dict[str, str]:
    """I3, FR-05: a test or added row. title and automation_file were copied from the library by C4
    ("none" for a manual test). action is the final action.
    """
    return {
        "run_id": run_id,
        "type": item.kind,  # "test" or "added"
        "test_id": item.test_id,
        "title": item.title,
        "status": item.status,
        "action": item.final_action,
        "automation_file": item.automation_file,
        "reason": reason,
        "ticket_quote": ticket_quote,
        "step_quotes": step_quotes,
    }


def write_csv(path: Path, rows: list[dict[str, str]]) -> None:
    """NFR-08, I3: write the export as UTF-8 with a byte order mark, so Excel reads it as UTF-8.

    Never leaves a partial file. The rows go to a new temporary file in the same folder, which then
    replaces path in one step. If anything fails, Ctrl+C included, the temporary file is removed and
    a file already at path is left as it was. Raises OSError if the export cannot be written.
    """
    handle, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".partial")  # a new, unique file
    temporary = Path(name)
    try:
        with open(handle, "w", encoding="utf-8-sig", newline="") as file:  # newline="": csv writes its own line ends
            writer = csv.DictWriter(file, fieldnames=COLUMNS)
            writer.writeheader()
            writer.writerows(rows)
        temporary.replace(path)  # one step: path is now the complete new export
    except BaseException:
        temporary.unlink(missing_ok=True)  # remove only what this function wrote
        raise


def path_problem(path: Path, inputs: tuple[Path, ...], log_path: Path) -> str | None:
    """FR-01, NFR-08: the --out checks, for an export path typed at a prompt. Returns why the path
    cannot be used, or None. The run log does not move, so the export may not land on it either.
    """
    if path.is_dir():
        return "it is a folder"
    if not path.parent.is_dir():
        return f"its folder does not exist: {path.parent}"
    if path.resolve() in [source.resolve() for source in inputs]:
        return "it is an input file"
    if path.resolve() == log_path.resolve():
        return "it is the run log"
    return None


def export(
    items: list[ReviewItem],
    run_id: str,
    out: Path,
    inputs: tuple[Path, ...],
    log_path: Path,
    read: Callable[[str], str] = input,
    write: Callable[[str], None] = print,
) -> tuple[Path, int]:
    """FR-08, I3, NFR-08 (SPEC 8): check the gate, then write the rows to out. If the file exists,
    ask before replacing it; if a path cannot be used or written, say why and ask for another. The
    decisions are kept throughout. Returns (the path written, the number of data rows). Raises
    ExportQuit on quit or end of input at a prompt; nothing is written then.
    """
    check_gate(items)  # FR-08: nothing is written while an item has no decision
    rows = export_rows(items, run_id)
    path = out
    while True:
        if path.exists() and not _ask_overwrite(path, read, write):
            path = _ask_path(inputs, log_path, read, write)
            continue
        try:
            write_csv(path, rows)
        except OSError as error:
            write(f"Cannot write {path}: {error.strerror or error}")
            path = _ask_path(inputs, log_path, read, write)
            continue
        return path, len(rows)


def _ask(prompt: str, read: Callable[[str], str], write: Callable[[str], None]) -> str:
    """Read one answer. quit (or q) and end of input raise ExportQuit at every export prompt."""
    try:
        answer = read(prompt).strip()
    except EOFError:
        write("")  # the cursor is still on the prompt line
        raise ExportQuit("end of input") from None
    if answer.lower() in ("quit", "q"):
        raise ExportQuit("quit")
    return answer


def _ask_overwrite(path: Path, read: Callable[[str], str], write: Callable[[str], None]) -> bool:
    """SPEC 8: ask before replacing an existing file. y replaces it; n asks for another path."""
    while True:
        answer = _ask(f"{path} already exists. Overwrite? [y / n / quit (q)]: ", read, write).lower()
        if answer in ("y", "yes"):
            return True
        if answer in ("n", "no"):
            return False
        write("Type one of: y / n / quit (q)")


def _ask_path(
    inputs: tuple[Path, ...], log_path: Path, read: Callable[[str], str], write: Callable[[str], None]
) -> Path:
    """SPEC 8: ask for another export path until one passes the --out checks. Surrounding double
    quotes are removed (Windows "Copy as path" adds them).
    """
    while True:
        answer = _ask("Export to another path [file path / quit (q)]: ", read, write).strip('"')
        if not answer:
            write("Type a file path, or quit (q).")
            continue
        path = Path(answer)
        problem = path_problem(path, inputs, log_path)
        if problem is None:
            return path
        write(f"Cannot use {path}: {problem}.")
