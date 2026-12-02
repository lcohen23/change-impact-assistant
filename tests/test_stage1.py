"""Stage 1 tests: C1 (cli.py) and C7 (run_record.py). No network calls."""

import csv
import hashlib
import json
from datetime import datetime
from pathlib import Path

import pytest

from impact_check import cli, config
from impact_check.cli import load_library, main
from impact_check.run_record import COUNT_NAMES, RunRecord, log_path_for

FIXTURES = (Path(__file__).parent / "fixtures").resolve()
DATA = (Path(__file__).parents[1] / "data").resolve()
VALID_TICKET = FIXTURES / "ticket_valid.txt"
VALID_LIBRARY = FIXTURES / "library_valid.csv"
DUPLICATE_LIBRARY = FIXTURES / "library_duplicate_id.csv"


def run(capsys, ticket, library, out):
    """Run the command once; return (exit code, stdout, stderr)."""
    code = main(["--ticket", str(ticket), "--library", str(library), "--out", str(out)])
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def read_log(out):
    """Return the run log next to export path `out` as a list of dicts, one per line."""
    return [json.loads(line) for line in log_path_for(out).read_text(encoding="utf-8").splitlines()]


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


# --- FR-02: valid inputs load ------------------------------------------------


def test_valid_ticket_and_library_load(capsys, tmp_path):
    """FR-02: a valid ticket and library load; run_started is logged; the run goes on through the (fake)
    AI call into review, where nothing is typed (end of input), so it stops there."""
    out = tmp_path / "t01.csv"
    code, stdout, stderr = run(capsys, VALID_TICKET, VALID_LIBRARY, out)

    assert code == cli.EXIT_QUIT  # no reviewer input in this test
    assert "Loaded ticket_valid.txt and 3 tests" in stdout
    assert "Review stopped (end of input)" in stdout
    assert "Warning" not in stderr
    events = read_log(out)
    assert [e["event"] for e in events] == ["run_started", "ai_response", "run_ended"]
    assert events[0]["test_count"] == 3
    assert events[2]["outcome"] == "quit"
    # No export exists yet: the log is the only file written.
    assert [p.name for p in tmp_path.iterdir()] == ["t01.log.jsonl"]


def test_multiline_steps_and_blank_automation_file_load():
    """FR-02: newlines inside a steps cell are kept, a blank automation_file loads as "", extra columns are ignored."""
    tests = load_library(VALID_LIBRARY)

    assert [t.id for t in tests] == ["TC-01", "TC-02", "TC-03"]
    assert tests[0].steps == (
        "1. Open the TaskTrail login page.\n"
        '2. Enter the email "member@example.com" and a valid password.\n'
        '3. Click "Log in".\n'
        "4. Verify the Projects dashboard is displayed."
    )
    assert tests[0].title == "Log in with valid credentials"
    assert tests[0].automation_file == "tests/e2e/test_login.py"
    assert tests[1].automation_file == ""  # manual test
    assert not hasattr(tests[0], "priority")  # the extra column is ignored


def test_library_with_byte_order_mark_loads(tmp_path):
    """FR-02: a UTF-8 library saved with a byte order mark (Excel "CSV UTF-8") still finds the id column."""
    library = tmp_path / "bom.csv"
    library.write_bytes(b"\xef\xbb\xbf" + VALID_LIBRARY.read_bytes())
    assert [t.id for t in load_library(library)] == ["TC-01", "TC-02", "TC-03"]


def test_real_test_library_loads(capsys, tmp_path):
    """FR-02: data/test_library.csv loads with 50 tests, 10 of them with a blank automation_file."""
    tests = load_library(DATA / "test_library.csv")

    assert len(tests) == 50
    assert sum(t.automation_file == "" for t in tests) == 10
    assert all("\n" in t.steps and "\r" not in t.steps for t in tests)

    code, stdout, stderr = run(capsys, DATA / "tickets" / "T01.txt", DATA / "test_library.csv", tmp_path / "t01.csv")
    assert code == cli.EXIT_QUIT  # reached review; no reviewer input in this test
    assert "Loaded T01.txt and 50 tests" in stdout
    assert "Warning" not in stderr


# --- FR-02: rejections --------------------------------------------------------


@pytest.mark.parametrize(
    ("ticket", "library", "message"),
    [
        ("ticket_empty.txt", "library_valid.csv", "ticket is empty"),
        ("ticket_blank.txt", "library_valid.csv", "ticket is empty"),
        ("ticket_valid.txt", "library_missing_column.csv", "library is missing required column: steps"),
        ("ticket_valid.txt", "library_no_rows.csv", "library has no test rows"),
        ("ticket_valid.txt", "library_duplicate_id.csv", "test ID repeats: TC-02"),
        # The test with the empty id is spreadsheet row 3 (header is row 1), though file line 4.
        ("ticket_valid.txt", "library_empty_id.csv", "row 3 has an empty id"),
    ],
    ids=["1-empty-ticket", "1-whitespace-ticket", "2-missing-column", "3-no-test-rows", "4-repeated-id", "5-empty-id"],
)
def test_each_input_rejection(capsys, tmp_path, ticket, library, message):
    """FR-02: each rejection (rules 1 to 5) exits 1, names the problem, and logs input_error then run_ended."""
    out = tmp_path / "t.csv"
    code, stdout, stderr = run(capsys, FIXTURES / ticket, FIXTURES / library, out)

    assert code == cli.EXIT_INPUT_ERROR
    assert message in stderr
    assert "Loaded" not in stdout
    events = read_log(out)
    assert [e["event"] for e in events] == ["input_error", "run_ended"]
    assert events[0]["reason"] == message
    assert events[1]["outcome"] == "failed"


@pytest.mark.parametrize(
    ("content", "message"),
    [(None, "ticket file not found"), (b"caf\xe9\n", "ticket file is not UTF-8 text")],  # Latin-1 "é"
    ids=["not-found", "not-utf8"],
)
def test_unreadable_ticket_is_an_input_error(capsys, tmp_path, content, message):
    """FR-02: a ticket file that is missing or not UTF-8 is rejected the same way, naming the file."""
    ticket = tmp_path / "ticket.txt"
    if content is not None:
        ticket.write_bytes(content)
    out = tmp_path / "t.csv"
    code, _, stderr = run(capsys, ticket, VALID_LIBRARY, out)

    assert code == cli.EXIT_INPUT_ERROR
    assert f"{message}: {ticket}" in stderr
    assert [e["event"] for e in read_log(out)] == ["input_error", "run_ended"]


# --- FR-01: arguments ---------------------------------------------------------


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["--ticket", str(VALID_TICKET), "--out", "t.csv"],
        ["--ticket", str(VALID_TICKET), "--library", str(VALID_LIBRARY)],
        ["--ticket", str(VALID_TICKET), "--library", str(VALID_LIBRARY), "--out", "t.csv", "--extra"],
        ["--ticket", str(VALID_TICKET), "--library", str(VALID_LIBRARY), "--out", "no_such_folder/t.csv"],
        ["--ticket", str(VALID_TICKET), "--library", str(VALID_LIBRARY), "--out", "."],
    ],
    ids=["no-arguments", "missing-library", "missing-out", "unknown-argument", "out-folder-missing", "out-is-folder"],
)
def test_bad_arguments_print_usage_and_write_no_log(capsys, tmp_path, monkeypatch, args):
    """FR-01: missing or invalid arguments print usage, exit 1, and write no log."""
    monkeypatch.chdir(tmp_path)  # relative --out paths point into the empty tmp_path
    code = main(args)
    stderr = capsys.readouterr().err

    assert code == cli.EXIT_INPUT_ERROR
    assert stderr.startswith("usage: impact-check")
    assert list(tmp_path.iterdir()) == []  # no log, no folder created


@pytest.mark.parametrize(
    ("ticket_name", "out"),
    [
        ("ticket.txt", "library.csv"),  # --out resolves to the library (relative vs absolute path)
        ("ticket.txt", "ticket.txt"),  # --out resolves to the ticket
        ("t.log.jsonl", "t.csv"),  # the run log for --out would be the ticket
    ],
    ids=["out-is-library", "out-is-ticket", "log-is-ticket"],
)
def test_out_on_an_input_file_prints_usage_and_writes_no_log(capsys, tmp_path, monkeypatch, ticket_name, out):
    """FR-01, NFR-08: an --out (or its run log) that resolves to an input prints usage, exits 1, writes nothing."""
    monkeypatch.chdir(tmp_path)
    ticket, library = tmp_path / ticket_name, tmp_path / "library.csv"
    ticket.write_bytes(VALID_TICKET.read_bytes())
    library.write_bytes(VALID_LIBRARY.read_bytes())
    before = {path.name: sha256(path) for path in tmp_path.iterdir()}

    code = main(["--ticket", str(ticket), "--library", str(library), "--out", out])
    stderr = capsys.readouterr().err

    assert code == cli.EXIT_INPUT_ERROR
    assert stderr.startswith("usage: impact-check")
    assert "an input file" in stderr
    assert {path.name: sha256(path) for path in tmp_path.iterdir()} == before  # no log, inputs unchanged


# --- I4: the run log cannot be written -------------------------------------------------


@pytest.mark.parametrize("library", [VALID_LIBRARY, DUPLICATE_LIBRARY], ids=["valid-inputs", "rejected-inputs"])
def test_unwritable_log_stops_the_run_with_exit_1(capsys, tmp_path, fake_ai, library):
    """I4: a run log that cannot be opened prints a message naming its path and exits 1, with no traceback,
    before any analysis."""
    log_path = tmp_path / "t.log.jsonl"
    log_path.mkdir()  # a folder where the log file should be, so opening the log fails
    code, stdout, stderr = run(capsys, VALID_TICKET, library, tmp_path / "t.csv")  # raises if a traceback escapes

    assert code == cli.EXIT_INPUT_ERROR
    assert f"cannot write the run log {log_path}" in stderr
    assert "Traceback" not in stderr
    assert "Loaded" not in stdout
    assert fake_ai.requests == []  # stopped before any AI request was sent


# --- NFR-06: more than 50 tests ---------------------------------------------------


@pytest.mark.parametrize(("count", "warned"), [(50, False), (51, True)])
def test_over_50_tests_warns_and_continues(capsys, tmp_path, count, warned):
    """NFR-06: above 50 tests the run warns that the 60-second target does not cover it, then continues."""
    library = tmp_path / "library.csv"
    with library.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["id", "title", "steps", "automation_file"])
        for n in range(1, count + 1):
            writer.writerow([f"TC-{n:02d}", f"Test {n}", "1. Open the app.\n2. Check the page.", ""])
    out = tmp_path / "t.csv"
    code, stdout, stderr = run(capsys, VALID_TICKET, library, out)

    assert ("60-second target" in stderr) is warned
    assert f"Loaded ticket_valid.txt and {count} tests" in stdout
    assert read_log(out)[0]["test_count"] == count
    assert code == cli.EXIT_QUIT  # the run continued past loading, through the fake AI call, into review


# --- NFR-10 / I4: the run log -------------------------------------------------------


def test_log_has_only_listed_fields_and_no_ticket_or_step_text(capsys, tmp_path):
    """NFR-10, I4: run_started, ai_response, input_error and run_ended carry only their listed fields;
    no source text is logged."""
    good, bad = tmp_path / "good.csv", tmp_path / "bad.csv"
    run(capsys, VALID_TICKET, VALID_LIBRARY, good)
    run(capsys, VALID_TICKET, DUPLICATE_LIBRARY, bad)
    events = read_log(good) + read_log(bad)

    base = {"time", "run_id", "event"}
    listed = {
        "run_started": base | {"model", "prompt_version", "ticket_file", "library_file", "test_count"},
        "ai_response": base | {"status", "duration_s"},
        "input_error": base | {"reason"},
        "run_ended": base | {"outcome", "counts"},
    }
    assert [e["event"] for e in events] == ["run_started", "ai_response", "run_ended", "input_error", "run_ended"]
    for event in events:
        assert set(event) == listed[event["event"]]
        datetime.fromisoformat(event["time"])  # raises if not ISO 8601
    assert events[0]["model"] == config.MODEL
    assert events[0]["prompt_version"] == config.PROMPT_VERSION

    # Every non-blank ticket line, step line and title from the inputs.
    source = [line for line in VALID_TICKET.read_text(encoding="utf-8").splitlines() if line.strip()]
    for library in (VALID_LIBRARY, DUPLICATE_LIBRARY):
        with library.open(encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                source += row["steps"].splitlines() + [row["title"]]
    logged = [str(value) for event in events for value in event.values()]
    for text in source:
        assert not any(text in value for value in logged), f"source text in log: {text!r}"


def test_log_is_named_after_the_export_and_appended(capsys, tmp_path):
    """I4: the log is <export stem>.log.jsonl next to the export; a second run appends lines with a new run_id."""
    assert log_path_for(Path("results/t01.csv")) == Path("results/t01.log.jsonl")

    out = tmp_path / "t01.csv"
    run(capsys, VALID_TICKET, VALID_LIBRARY, out)
    run(capsys, VALID_TICKET, VALID_LIBRARY, out)
    events = read_log(out)

    assert len(events) == 6  # run_started, ai_response, run_ended for each run
    first_run, second_run = {e["run_id"] for e in events[:3]}, {e["run_id"] for e in events[3:]}
    assert len(first_run) == 1 and len(second_run) == 1 and first_run != second_run


EVENT_FIELDS = {
    "run_started": {"model": "m", "prompt_version": "v1", "ticket_file": "t.txt", "library_file": "l.csv", "test_count": 3},
    "input_error": {"reason": "ticket is empty"},
    "ai_response": {"status": "ok", "duration_s": 1.5},
    "candidate": {"test_id": "TC-01", "group": "likely", "action": "update"},
    "removed": {"item_id": "R1", "test_id": "TC-99", "reason": "unknown test ID"},
    "duplicate": {"test_id": "TC-01"},
    "decision": {"item_id": "L1", "status": "accepted", "final_action": "update"},
    "added": {"test_id": "TC-05"},
    "run_ended": {"outcome": "exported"},
}
# Fields the record fills itself: run_ended carries every count (all zero for a new record).
FILLED_BY_RECORD = {"run_ended": {"counts": dict.fromkeys(COUNT_NAMES, 0)}}


@pytest.mark.parametrize("event", EVENT_FIELDS)
def test_each_event_writes_only_its_listed_fields(tmp_path, event):
    """NFR-10, I4: each C7 event method writes exactly its SPEC Section 9 fields and refuses any other field."""
    record = RunRecord("run-1", tmp_path / "t.log.jsonl")
    getattr(record, event)(**EVENT_FIELDS[event])
    [line] = read_log(tmp_path / "t.csv")
    expected = {"time": line["time"], "run_id": "run-1", "event": event, **EVENT_FIELDS[event]}
    assert line == expected | FILLED_BY_RECORD.get(event, {})

    with pytest.raises(TypeError):
        getattr(record, event)(**EVENT_FIELDS[event], ticket_text="must not be logged")


def test_event_values_outside_the_spec_lists_are_refused(tmp_path):
    """NFR-10: free text cannot pass as a status, group, removal reason, outcome or count."""
    record = RunRecord("run-1", tmp_path / "t.log.jsonl")
    with pytest.raises(ValueError):
        record.ai_response(status="the model said no", duration_s=1.0)
    with pytest.raises(ValueError):
        record.candidate(test_id="TC-01", group="maybe", action="update")
    with pytest.raises(ValueError):
        record.removed(item_id="R1", test_id="TC-01", reason="The step does not mention 2FA")
    with pytest.raises(ValueError):
        record.run_ended(outcome="stopped because the model said so")
    with pytest.raises(ValueError):
        record.set_count("note", 1)  # not a SPEC 9 count name
    with pytest.raises(ValueError):
        record.set_count("exported_rows", "free text")
    assert not (tmp_path / "t.log.jsonl").exists()


# --- NFR-08: inputs are never modified -----------------------------------------------------


def test_input_files_are_unchanged_after_a_run(capsys, tmp_path):
    """NFR-08: ticket and library files are byte-for-byte the same after valid and rejected runs."""
    inputs = [VALID_TICKET, VALID_LIBRARY, DUPLICATE_LIBRARY, DATA / "tickets" / "T01.txt", DATA / "test_library.csv"]
    before = {path: sha256(path) for path in inputs}

    run(capsys, VALID_TICKET, VALID_LIBRARY, tmp_path / "a.csv")
    run(capsys, VALID_TICKET, DUPLICATE_LIBRARY, tmp_path / "b.csv")
    run(capsys, DATA / "tickets" / "T01.txt", DATA / "test_library.csv", tmp_path / "c.csv")

    assert {path: sha256(path) for path in inputs} == before
