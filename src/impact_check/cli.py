"""C1: command line, input loading and the FR-02 input rules (SPEC Sections 1 and 2).

    impact-check --ticket <file.txt> --library <file.csv> --out <file.csv>
"""

import argparse
import csv
import io
import sys
from pathlib import Path

from impact_check import ai_client, config
from impact_check.ai_client import MissingCredentialError
from impact_check.evidence import SchemaError, check_quotes, parse_response
from impact_check.export import ExportQuit, export
from impact_check.models import ReviewItem, TestCase, Ticket
from impact_check.prompt_builder import build_request, load_prompt
from impact_check.review import ReviewQuit, review
from impact_check.run_record import LogWriteError, RunRecord, log_path_for, new_run_id

# Exit codes (SPEC Section 1).
EXIT_EXPORTED = 0
EXIT_INPUT_ERROR = 1  # input or credential error
EXIT_AI_ERROR = 2  # AI service or schema failure
EXIT_QUIT = 3  # run stopped before export (quit, Ctrl+C, or end of input)

REQUIRED_COLUMNS = ("id", "title", "steps", "automation_file")
TIMED_TEST_LIMIT = 50  # NFR-06: the 60-second target covers up to 50 tests


class UsageError(Exception):
    """FR-01: the command-line arguments are missing or invalid."""


class InputError(Exception):
    """FR-02: an input file was rejected. The message names the problem."""


class _ArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        """FR-01: raise instead of exiting, so main() can print usage and return 1 (argparse would exit 2)."""
        raise UsageError(message)


def build_parser() -> argparse.ArgumentParser:
    parser = _ArgumentParser(prog="impact-check", description="Suggest which tests a change ticket affects.")
    parser.add_argument("--ticket", required=True, type=Path, metavar="FILE.txt", help="change ticket (UTF-8 text)")
    parser.add_argument("--library", required=True, type=Path, metavar="FILE.csv", help="test library export (UTF-8 CSV)")
    parser.add_argument("--out", required=True, type=Path, metavar="FILE.csv", help="export to write; the run log goes next to it")
    return parser


def parse_args(parser: argparse.ArgumentParser, argv: list[str] | None) -> argparse.Namespace:
    """FR-01, NFR-08: read --ticket, --library and --out. --out must name a file in a folder that
    exists, and neither the export nor its run log may be the ticket or library file.
    """
    args = parser.parse_args(argv)
    if args.out.is_dir():
        parser.error(f"--out is a folder, not a file: {args.out}")
    if not args.out.parent.is_dir():
        parser.error(f"--out folder does not exist: {args.out.parent}")
    # NFR-08: no output may land on an input file. resolve() turns relative paths and ".."
    # into one absolute form; on Windows, paths also compare without regard to letter case.
    inputs = (args.ticket.resolve(), args.library.resolve())
    if args.out.resolve() in inputs:
        parser.error(f"--out is an input file: {args.out}")
    if log_path_for(args.out).resolve() in inputs:
        parser.error(f"the run log for --out would be an input file: {log_path_for(args.out)}")
    return args


def _read_text(path: Path, label: str) -> str:
    """NFR-08: read an input file as UTF-8. Input files are only ever opened for reading.

    "utf-8-sig" also drops the byte order mark that Excel writes at the start of a
    "CSV UTF-8" file; otherwise the first column name would not match "id".
    Line endings are read as "\\n".
    """
    try:
        return path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        raise InputError(f"{label} file not found: {path}") from None
    except UnicodeDecodeError:
        raise InputError(f"{label} file is not UTF-8 text: {path}") from None
    except OSError:
        raise InputError(f"{label} file cannot be read: {path}") from None


def load_ticket(path: Path) -> Ticket:
    """FR-02: read the ticket; reject it if it is empty or whitespace only (rule 1)."""
    text = _read_text(path, "ticket")
    if not text.strip():
        raise InputError("ticket is empty")
    return Ticket(file_name=path.name, text=text)


def _cell(row: dict[str, str | None], column: str) -> str:
    """Return one cell with surrounding whitespace removed ("" if the row is short)."""
    return (row[column] or "").strip()


def load_library(path: Path) -> list[TestCase]:
    """FR-02: read the test library; reject a missing column (rule 2), no test rows (rule 3),
    a repeated test ID (rule 4) or an empty test ID (rule 5, added at the Stage 1 review).
    Extra columns are ignored. A steps cell keeps its newlines.
    """
    text = _read_text(path, "library")
    try:
        reader = csv.DictReader(io.StringIO(text))
        columns = reader.fieldnames or []
        rows = list(reader)
    except csv.Error:
        raise InputError(f"library file is not a valid CSV file: {path}") from None

    missing = [name for name in REQUIRED_COLUMNS if name not in columns]
    if missing:
        noun = "column" if len(missing) == 1 else "columns"
        raise InputError(f"library is missing required {noun}: {', '.join(missing)}")
    if not rows:
        raise InputError("library has no test rows")

    tests: list[TestCase] = []
    seen_ids: set[str] = set()
    # Rows are numbered as a spreadsheet shows them: the header is row 1, the first test is row 2.
    for row_number, row in enumerate(rows, start=2):
        test = TestCase(
            id=_cell(row, "id"),
            title=_cell(row, "title"),
            steps=_cell(row, "steps"),
            automation_file=_cell(row, "automation_file"),
        )
        if not test.id:
            raise InputError(f"row {row_number} has an empty id")
        if test.id in seen_ids:
            raise InputError(f"test ID repeats: {test.id}")
        seen_ids.add(test.id)
        tests.append(test)
    return tests


def _run(args: argparse.Namespace, record: RunRecord) -> int:
    """FR-02, NFR-06: load and check both inputs, log the result, and return the exit code."""
    try:
        ticket = load_ticket(args.ticket)
        tests = load_library(args.library)
    except InputError as error:
        print(f"Input error: {error}", file=sys.stderr)
        record.input_error(reason=str(error))
        record.run_ended(outcome="failed")
        return EXIT_INPUT_ERROR

    record.ticket = ticket
    record.tests = tests
    if len(tests) > TIMED_TEST_LIMIT:
        print(
            f"Warning: the library has {len(tests)} tests. "
            f"The 60-second target only covers up to {TIMED_TEST_LIMIT} tests.",
            file=sys.stderr,
        )
    record.run_started(
        model=config.MODEL,
        prompt_version=config.PROMPT_VERSION,
        ticket_file=str(args.ticket),
        library_file=str(args.library),
        test_count=len(tests),
    )
    print(f"Loaded {ticket.file_name} and {len(tests)} tests")
    return _analyse(args, ticket, tests, record)


def _analyse(args: argparse.Namespace, ticket: Ticket, tests: list[TestCase], record: RunRecord) -> int:
    """I2 (SPEC 5): C2 builds the request, C3 sends it, C4 checks the answer, C5 runs the review,
    C6 writes the export. Returns the exit code. A log write that fails raises LogWriteError: main() exits 1.
    """
    request = build_request(load_prompt(config.PROMPT_VERSION), ticket, tests)  # C2
    try:
        reply = ai_client.send(request)  # C3
    except MissingCredentialError as error:
        # SPEC 1: a credential error is exit 1. The key was read before any client was made: nothing was sent.
        print(f"Credential error: {error}", file=sys.stderr)
        record.input_error(reason=str(error))
        record.run_ended(outcome="failed")
        return EXIT_INPUT_ERROR
    if reply.status != "ok":
        # SPEC 5: error or timeout: message naming the cause, no partial results, no export, exit 2.
        print(f"AI service {reply.status}: {reply.message}", file=sys.stderr)
        record.ai_response(status=reply.status, duration_s=reply.duration_s)
        record.run_ended(outcome="failed")
        return EXIT_AI_ERROR
    try:
        candidates, uncovered = parse_response(reply.text)  # C4 schema check
    except SchemaError as error:
        print(f"Schema error: the AI response does not match the schema: {error}", file=sys.stderr)
        record.ai_response(status="schema_error", duration_s=reply.duration_s)
        record.run_ended(outcome="failed")
        return EXIT_AI_ERROR
    record.ai_response(status="ok", duration_s=reply.duration_s)
    result = check_quotes(candidates, uncovered, ticket, tests, record)  # C4 quote check
    record.set_count("uncovered_suggested", sum(item.kind == "uncovered" for item in result.items))
    try:
        items = review(result, tests, record)  # C5: every item gets one decision
    except ReviewQuit as stop:
        # SPEC 1, FR-07: quit or end of input before export: nothing is written, exit 3.
        print(f"Review stopped ({stop}): nothing exported.")
        record.run_ended(outcome="quit")
        return EXIT_QUIT
    return _export(args, items, record)


def _export(args: argparse.Namespace, items: list[ReviewItem], record: RunRecord) -> int:
    """FR-08, I3 (SPEC 8): C6 writes the export, asking for another path if needed. On success, print
    the export and log paths, end the run as exported, exit 0. The log stays at its first path.
    """
    try:
        path, rows = export(items, record.run_id, args.out, (args.ticket, args.library), record.log_path)  # C6
    except ExportQuit as stop:
        # SPEC 1, SPEC 8: quit or end of input at an export prompt: nothing is written, exit 3.
        print(f"Export stopped ({stop}): nothing exported.")
        record.run_ended(outcome="quit")
        return EXIT_QUIT
    record.set_count("exported_rows", rows)
    print(f"Exported {rows} rows to {path}")
    print(f"Run log: {record.log_path}")
    record.run_ended(outcome="exported")
    return EXIT_EXPORTED


def _run_until_ctrl_c(args: argparse.Namespace, record: RunRecord) -> int:
    """SPEC 7: Ctrl+C at any point of the run (loading, waiting for the AI, review, the export prompts)
    stops it like a quit: a message, no traceback, no export, run_ended outcome quit once the log
    exists, exit 3. A Ctrl+C while the export is being written leaves no partial file (C6).
    """
    try:
        return _run(args, record)
    except KeyboardInterrupt:
        print("\nRun stopped (Ctrl+C): nothing exported.")  # "\n": the cursor may be on a prompt line
        if record.log_started and not record.ended and not record.log_failed:
            record.run_ended(outcome="quit")  # a LogWriteError here reaches main(): exit 1
        return EXIT_QUIT


def _use_utf8_output() -> None:
    """Write stdout and stderr as UTF-8, replacing anything that cannot be encoded. Review prints the
    AI's text; when output is redirected on Windows, Python would otherwise use the local code page,
    and one character outside it would crash the run. Streams that are not text files (a test's
    StringIO, or None without a console) are left alone.
    """
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors="replace")


def main(argv: list[str] | None = None) -> int:
    """FR-01: run impact-check and return the exit code (SPEC Section 1)."""
    _use_utf8_output()
    parser = build_parser()
    try:
        args = parse_args(parser, argv)
    except UsageError as error:
        # No log is written: without a valid --out there is no export folder to put it in.
        parser.print_usage(sys.stderr)
        print(f"impact-check: error: {error}", file=sys.stderr)
        return EXIT_INPUT_ERROR

    record = RunRecord(new_run_id(), log_path_for(args.out))
    try:
        return _run_until_ctrl_c(args, record)
    except LogWriteError as error:
        # I4: a run log that cannot be opened or written stops the run: message naming the path, exit 1.
        # The first log line is written before any analysis, so an unusable log is caught first.
        print(f"Error: {error}", file=sys.stderr)
        return EXIT_INPUT_ERROR
    finally:
        # SPEC Section 9: run_ended is written on every exit path once the log exists,
        # including an unexpected error, but not to a log that has just failed.
        if record.log_started and not record.ended and not record.log_failed:
            record.run_ended(outcome="failed")


if __name__ == "__main__":
    sys.exit(main())
