"""Stage 5 tests: C6 (export.py), its wiring in cli.py, and the run_ended counts (C7).

Runs go through main() with the fake AI client from conftest.py and a scripted keyboard (a fake
sys.stdin). AI responses are saved fixtures. No network calls.
"""

import csv
import hashlib
import io
import json
import shutil
from pathlib import Path

import pytest

from impact_check import cli
from impact_check.cli import load_library, load_ticket, main
from impact_check.evidence import check_evidence, normalize
from impact_check.export import COLUMNS, ExportGateError, export
from impact_check.run_record import COUNT_NAMES, RunRecord, log_path_for

FIXTURES = (Path(__file__).parent / "fixtures").resolve()
TICKET = FIXTURES / "ticket_valid.txt"
LIBRARY = FIXTURES / "library_valid.csv"


def raw(name):
    return (FIXTURES / "ai_responses" / name).read_text(encoding="utf-8")


# valid.json:          TC-02 (likely, update), TC-01 (possibly, update), U1. Nothing removed.
# review_session.json: TC-02 (likely, retire), TC-03 (possibly, update), U1.
#                      Removed: TC-01 (step quote not found), TC-07 (unknown test ID), U2 (ticket quote not found).
VALID = raw("valid.json")
SESSION = raw("review_session.json")
OLD_EXPORT = "old export, not to be lost\n"
PATH_PROMPT = "Export to another path [file path / quit (q)]: "


def overwrite_prompt(path):
    return f"{path} already exists. Overwrite? [y / n / quit (q)]: "


def run(capsys, monkeypatch, out, *typed, ticket=TICKET, library=LIBRARY, stdin=None):
    """Run impact-check with these lines typed at the prompts; return (exit code, stdout, stderr)."""
    monkeypatch.setattr("sys.stdin", stdin or io.StringIO("".join(line + "\n" for line in typed)))
    code = main(["--ticket", str(ticket), "--library", str(library), "--out", str(out)])
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def read_export(path):
    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def read_log(out):
    return [json.loads(line) for line in log_path_for(out).read_text(encoding="utf-8").splitlines()]


def counts(**not_zero):
    return dict.fromkeys(COUNT_NAMES, 0) | not_zero


class CtrlC:
    """A keyboard on which the reviewer types these lines, then presses Ctrl+C."""

    def __init__(self, *lines):
        self.lines = list(lines)

    def readline(self):
        if self.lines:
            return self.lines.pop(0) + "\n"
        raise KeyboardInterrupt


def partial_files(folder):
    return [path.name for path in Path(folder).rglob("*.partial")]


# --- FR-08: the export gate -----------------------------------------------------------------------


def test_export_gate_refuses_a_suggested_item(tmp_path):
    """FR-08: C6 refuses to write while any item still has status suggested (here one of three).
    Nothing is written and nothing is asked."""
    record = RunRecord("run-1", tmp_path / "t.log.jsonl")
    result = check_evidence(VALID, load_ticket(TICKET), load_library(LIBRARY), record)
    for item in result.items[:2]:
        item.status, item.final_action = "accepted", item.action  # U1 stays "suggested"
    out = tmp_path / "t.csv"

    def no_prompt_expected(prompt):
        raise AssertionError(f"asked: {prompt}")

    with pytest.raises(ExportGateError, match="no decision yet for: U1"):
        export(result.items, "run-1", out, (TICKET, LIBRARY), record.log_path, read=no_prompt_expected)
    assert sorted(path.name for path in tmp_path.iterdir()) == ["t.log.jsonl"]


# --- FR-08, I3, FR-05, NFR-03: what the export holds --------------------------------------------------


def test_export_rows_columns_and_order(capsys, tmp_path, monkeypatch, fake_ai):
    """FR-08, I3: the header is the SPEC 8 columns. Rows: accepted test items in review order (the
    final action), then added tests, then accepted uncovered items (status and ticket quote). Step quotes
    are joined with " | ". Fields that do not apply are empty. The file is UTF-8 with a BOM.
    """
    fake_ai.reply_text = VALID
    out = tmp_path / "t.csv"
    code, stdout, _ = run(capsys, monkeypatch, out, "accept", "change", "accept", "add TC-03", "update", "finish")
    run_id = read_log(out)[0]["run_id"]

    assert code == cli.EXIT_EXPORTED
    assert out.read_bytes().startswith(b"\xef\xbb\xbf" + ",".join(COLUMNS).encode() + b"\r\n")
    assert read_export(out) == [
        {
            "run_id": run_id, "type": "test", "test_id": "TC-02",
            "title": "Account locks after failed login attempts", "status": "accepted", "action": "update",
            "automation_file": "none",
            "reason": "Lockout now comes after three attempts and lasts 30 minutes, not five attempts and 15 minutes.",
            "ticket_quote": "After three failed login attempts in a row, the account is locked for 30 minutes.",
            "step_quotes": "Enter an incorrect password five times in a row. | "
            'Verify the message "Your account is locked for 15 minutes" is displayed.',
        },
        {
            "run_id": run_id, "type": "test", "test_id": "TC-01",
            "title": "Log in with valid credentials", "status": "accepted with changed action", "action": "retire",
            "automation_file": "tests/e2e/test_login.py",
            "reason": "Valid logins use the same login page, but the test never fails an attempt.",
            "ticket_quote": "The message on the login page changes",
            "step_quotes": "Open the TaskTrail login page.",
        },
        {
            "run_id": run_id, "type": "added", "test_id": "TC-03",
            "title": "Create a project", "status": "added by reviewer", "action": "update",
            "automation_file": "tests/e2e/test_projects.py",
            "reason": "", "ticket_quote": "", "step_quotes": "",
        },
        {
            "run_id": run_id, "type": "uncovered", "test_id": "", "title": "", "status": "accepted", "action": "",
            "automation_file": "", "reason": "",
            "ticket_quote": "Users can't reset their password while the account is locked.", "step_quotes": "",
        },
    ]  # fmt: skip
    assert f"Exported 4 rows to {out}" in stdout
    assert f"Run log: {log_path_for(out)}" in stdout


def test_rejected_items_never_appear(capsys, tmp_path, monkeypatch, fake_ai):
    """FR-08: a rejected test item and a rejected uncovered item are not exported."""
    fake_ai.reply_text = SESSION
    out = tmp_path / "t.csv"
    run(capsys, monkeypatch, out, "change", "reject", "reject", "add TC-01", "update", "finish")
    rows = read_export(out)
    exported = out.read_text(encoding="utf-8-sig")

    assert [(row["type"], row["test_id"], row["status"], row["action"]) for row in rows] == [
        ("test", "TC-02", "accepted with changed action", "update"),
        ("added", "TC-01", "added by reviewer", "update"),
    ]
    assert "TC-03" not in exported and "Creating a project starts by logging in" not in exported
    assert "Users can't reset their password" not in exported  # U1, rejected


def test_title_and_automation_file_match_the_library(capsys, tmp_path, monkeypatch, fake_ai):
    """FR-05: every test and added row has the library's title and automation file; a manual test
    (blank automation_file in the library) is exported as "none"."""
    fake_ai.reply_text = VALID
    out = tmp_path / "t.csv"
    run(capsys, monkeypatch, out, "accept", "accept", "reject", "add TC-03", "retire", "finish")
    library = {test.id: test for test in load_library(LIBRARY)}
    rows = [row for row in read_export(out) if row["type"] in ("test", "added")]

    assert [row["test_id"] for row in rows] == ["TC-02", "TC-01", "TC-03"]
    for row in rows:
        test = library[row["test_id"]]
        assert row["title"] == test.title
        assert row["automation_file"] == (test.automation_file or "none")
    assert rows[0]["automation_file"] == "none"  # TC-02 is manual


def every_item_accepted(reply, tmp_path):
    """The answers that accept every item C4 keeps for this reply, then finish."""
    record = RunRecord("count", tmp_path / "count.log.jsonl")
    result = check_evidence(reply, load_ticket(TICKET), load_library(LIBRARY), record)
    return ["accept"] * len(result.items) + ["finish"]


@pytest.mark.parametrize("response", ["valid.json", "whitespace.json", "curly_quotes.json", "review_session.json"])
def test_exported_quotes_pass_the_quote_check(capsys, tmp_path, monkeypatch, fake_ai, response):
    """NFR-03: every ticket quote and step quote in the export, read back from the file, still passes
    the quote check against the source files: each ticket quote is in the ticket, and each step quote
    fits inside one step of that test in the library."""
    fake_ai.reply_text = raw(response)
    out = tmp_path / "t.csv"
    code, _, _ = run(capsys, monkeypatch, out, *every_item_accepted(raw(response), tmp_path))
    ticket_text = normalize(load_ticket(TICKET).text)
    library = {test.id: test for test in load_library(LIBRARY)}
    rows = read_export(out)

    assert code == cli.EXIT_EXPORTED
    assert any(row["step_quotes"] for row in rows)  # there are quotes to check
    for row in rows:
        if row["ticket_quote"]:
            assert normalize(row["ticket_quote"]) in ticket_text
        if row["step_quotes"]:
            steps = [normalize(step) for step in library[row["test_id"]].steps.splitlines()]
            for quote in row["step_quotes"].split(" | "):
                assert normalize(quote) and any(normalize(quote) in step for step in steps)


def test_added_tests_have_empty_reason_and_quotes(capsys, tmp_path, monkeypatch, fake_ai):
    """NFR-03: a test added from the removed list is exported with empty reason and quotes; the AI's
    failed reason and quote for it never reach the export."""
    fake_ai.reply_text = SESSION
    out = tmp_path / "t.csv"
    run(capsys, monkeypatch, out, "accept", "accept", "accept", "add TC-01", "retire", "finish")
    [added] = [row for row in read_export(out) if row["type"] == "added"]
    exported = out.read_text(encoding="utf-8-sig")

    assert (added["test_id"], added["status"], added["action"]) == ("TC-01", "added by reviewer", "retire")
    assert (added["reason"], added["ticket_quote"], added["step_quotes"]) == ("", "", "")
    assert "Valid logins use the same login page that now shows the lockout message." not in exported
    assert "Open the login page." not in exported


def test_header_only_export_when_everything_is_rejected(capsys, tmp_path, monkeypatch, fake_ai):
    """FR-08, I3: with nothing accepted or added the export holds the header row only, and the run
    is still a success: exit 0, run_ended outcome exported, exported_rows 0."""
    fake_ai.reply_text = VALID
    out = tmp_path / "t.csv"
    code, stdout, _ = run(capsys, monkeypatch, out, "reject", "reject", "reject", "finish")

    assert code == cli.EXIT_EXPORTED
    assert out.read_bytes() == b"\xef\xbb\xbf" + ",".join(COLUMNS).encode() + b"\r\n"
    assert f"Exported 0 rows to {out}" in stdout
    assert (read_log(out)[-1]["outcome"], read_log(out)[-1]["counts"]["exported_rows"]) == ("exported", 0)


# --- SPEC 8: existing files, other paths, failures ----------------------------------------------------


def test_existing_export_is_replaced_after_yes(capsys, tmp_path, monkeypatch, fake_ai):
    """SPEC 8: an existing export file is replaced only after the reviewer answers y."""
    fake_ai.reply_text = VALID
    out = tmp_path / "t.csv"
    out.write_text(OLD_EXPORT, encoding="utf-8")
    code, stdout, _ = run(capsys, monkeypatch, out, "accept", "accept", "accept", "finish", "y")

    assert code == cli.EXIT_EXPORTED
    assert overwrite_prompt(out) in stdout
    assert len(read_export(out)) == 3
    assert sorted(path.name for path in tmp_path.iterdir()) == ["t.csv", "t.log.jsonl"]


def test_existing_export_is_kept_after_no_and_a_new_path(capsys, tmp_path, monkeypatch, fake_ai):
    """SPEC 8: after n the reviewer types another path; the existing file is left byte for byte, the
    export goes to the new path, and the log stays at its first path. An unknown answer asks again,
    and a path in double quotes (as Windows "Copy as path" gives it) is accepted."""
    fake_ai.reply_text = VALID
    out, other = tmp_path / "t.csv", tmp_path / "other.csv"
    out.write_text(OLD_EXPORT, encoding="utf-8")
    code, stdout, _ = run(capsys, monkeypatch, out, "accept", "accept", "accept", "finish", "maybe", "n", f'"{other}"')

    assert code == cli.EXIT_EXPORTED
    assert stdout.count(overwrite_prompt(out)) == 2  # "maybe" is refused and the question asked again
    assert out.read_text(encoding="utf-8") == OLD_EXPORT
    assert len(read_export(other)) == 3
    assert f"Exported 3 rows to {other}" in stdout and f"Run log: {log_path_for(out)}" in stdout
    assert sorted(path.name for path in tmp_path.iterdir()) == ["other.csv", "t.csv", "t.log.jsonl"]
    assert read_log(out)[-1]["outcome"] == "exported"


@pytest.mark.parametrize(
    ("bad", "problem"),
    [
        (lambda tmp: tmp / "missing" / "x.csv", "its folder does not exist"),
        (lambda tmp: tmp, "it is a folder"),
        (lambda tmp: TICKET, "it is an input file"),
        (lambda tmp: LIBRARY, "it is an input file"),
        (lambda tmp: tmp / "t.log.jsonl", "it is the run log"),
    ],
    ids=["missing-folder", "a-folder", "the-ticket", "the-library", "the-run-log"],
)
def test_a_new_path_gets_the_out_checks(capsys, tmp_path, monkeypatch, fake_ai, bad, problem):
    """SPEC 8, NFR-08: a path typed at the prompt gets the --out checks (its folder exists, it is not a
    folder, not an input file), and it may not be the run log. A refused path asks again."""
    fake_ai.reply_text = VALID
    out, good = tmp_path / "t.csv", tmp_path / "good.csv"
    out.write_text(OLD_EXPORT, encoding="utf-8")
    bad_path = bad(tmp_path)
    code, stdout, _ = run(capsys, monkeypatch, out, "accept", "accept", "accept", "finish", "n", "", str(bad_path), str(good))

    assert code == cli.EXIT_EXPORTED
    assert "Type a file path, or quit (q)." in stdout
    assert f"Cannot use {bad_path}: {problem}" in stdout
    assert stdout.count(PATH_PROMPT) == 3
    assert len(read_export(good)) == 3
    assert read_log(out)[0]["event"] == "run_started"  # the run log is intact


def fail_first_write(monkeypatch):
    """Make the first export write fail halfway: the header and one row are written, then the disk is full."""
    original = csv.DictWriter.writerows
    calls = []

    def writerows(self, rows):
        calls.append(rows)
        if len(calls) == 1:
            self.writerow(rows[0])
            raise OSError(28, "No space left on device")
        return original(self, rows)

    monkeypatch.setattr(csv.DictWriter, "writerows", writerows)


def test_failed_write_then_a_good_path_keeps_decisions_and_leaves_no_partial_file(
    capsys, tmp_path, monkeypatch, fake_ai
):
    """SPEC 8, NFR-08: if the export cannot be written, the reason is shown, nothing is left behind,
    and the reviewer gives another path; the decisions are kept (not asked again)."""
    fake_ai.reply_text = VALID
    fail_first_write(monkeypatch)
    out, good = tmp_path / "t.csv", tmp_path / "good.csv"
    code, stdout, _ = run(capsys, monkeypatch, out, "accept", "change", "reject", "finish", str(good))

    assert code == cli.EXIT_EXPORTED
    assert f"Cannot write {out}: No space left on device" in stdout
    assert not out.exists() and partial_files(tmp_path) == []
    assert [(row["test_id"], row["status"]) for row in read_export(good)] == [
        ("TC-02", "accepted"),
        ("TC-01", "accepted with changed action"),
    ]
    assert sum(event["event"] == "decision" for event in read_log(out)) == 3  # each item decided once


def test_failed_overwrite_leaves_the_old_file(capsys, tmp_path, monkeypatch, fake_ai):
    """NFR-08: a write that fails after y leaves the existing file exactly as it was, and no partial file."""
    fake_ai.reply_text = VALID
    fail_first_write(monkeypatch)
    out = tmp_path / "t.csv"
    out.write_text(OLD_EXPORT, encoding="utf-8")
    code, stdout, _ = run(capsys, monkeypatch, out, "accept", "accept", "accept", "finish", "y", "q")

    assert code == cli.EXIT_QUIT
    assert out.read_text(encoding="utf-8") == OLD_EXPORT
    assert partial_files(tmp_path) == []


@pytest.mark.parametrize(
    ("after_review", "message"),
    [
        (["quit"], "Export stopped (quit): nothing exported."),
        (["Q"], "Export stopped (quit): nothing exported."),
        (["n", "q"], "Export stopped (quit): nothing exported."),
        ([], "Export stopped (end of input): nothing exported."),
        ("ctrl-c", "Run stopped (Ctrl+C): nothing exported."),
    ],
    ids=["quit", "Q", "quit-at-path-prompt", "end-of-input", "ctrl-c"],
)
def test_quit_at_an_export_prompt_exits_3_without_export(capsys, tmp_path, monkeypatch, fake_ai, after_review, message):
    """SPEC 8, SPEC 1: quit, Ctrl+C or end of input at an export prompt: no export (the existing file
    is untouched), run_ended outcome quit with the decisions counted, exit 3."""
    fake_ai.reply_text = VALID
    out = tmp_path / "t.csv"
    out.write_text(OLD_EXPORT, encoding="utf-8")
    review_answers = ["accept", "change", "reject", "finish"]
    if after_review == "ctrl-c":
        code, stdout, stderr = run(capsys, monkeypatch, out, stdin=CtrlC(*review_answers))
    else:
        code, stdout, stderr = run(capsys, monkeypatch, out, *review_answers, *after_review)

    assert code == cli.EXIT_QUIT
    assert message in stdout
    assert "Traceback" not in stderr
    assert out.read_text(encoding="utf-8") == OLD_EXPORT
    assert sorted(path.name for path in tmp_path.iterdir()) == ["t.csv", "t.log.jsonl"]
    end = read_log(out)[-1]
    assert (end["event"], end["outcome"]) == ("run_ended", "quit")
    assert end["counts"] == counts(tests_suggested=2, uncovered_suggested=1, accepted=1, accepted_changed=1, rejected=1)


# --- NFR-08: inputs untouched, only the export and the log written --------------------------------------


def snapshot(folder):
    """Every file under folder, as {relative path: sha256 of its bytes}."""
    return {
        path.relative_to(folder).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(folder.rglob("*"))
        if path.is_file()
    }


def test_inputs_unchanged_and_only_the_export_and_log_written(capsys, tmp_path, monkeypatch, fake_ai):
    """NFR-08: after a full exported run the ticket and library are byte-for-byte unchanged, and the
    only new files anywhere under the run's folders are the export and its log."""
    fake_ai.reply_text = SESSION
    (tmp_path / "inputs").mkdir()
    (tmp_path / "out").mkdir()
    ticket = Path(shutil.copy(TICKET, tmp_path / "inputs"))
    library = Path(shutil.copy(LIBRARY, tmp_path / "inputs"))
    fixtures_before, before = snapshot(FIXTURES), snapshot(tmp_path)

    code, _, _ = run(
        capsys, monkeypatch, tmp_path / "out" / "t.csv",
        "change", "reject", "accept", "add TC-01", "update", "finish",
        ticket=ticket, library=library,
    )  # fmt: skip
    after = snapshot(tmp_path)

    assert code == cli.EXIT_EXPORTED
    assert {path: digest for path, digest in after.items() if path in before} == before  # inputs unchanged
    assert set(after) - set(before) == {"out/t.csv", "out/t.log.jsonl"}
    assert snapshot(FIXTURES) == fixtures_before


# --- SPEC 9: run_ended counts ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("reply", "typed", "outcome", "expected"),
    [
        (
            SESSION, ["change", "reject", "accept", "add TC-01", "update", "finish"], "exported",
            counts(tests_suggested=2, uncovered_suggested=1, removed=3, accepted=1, accepted_changed=1,
                   rejected=1, added=1, exported_rows=3),
        ),
        (
            SESSION, ["change", "quit"], "quit",
            counts(tests_suggested=2, uncovered_suggested=1, removed=3, accepted_changed=1),
        ),
        (raw("duplicates.json"), ["quit"], "quit", counts(tests_suggested=1, removed=1, duplicates=2)),
        ("not json", [], "failed", counts()),
    ],
    ids=["exported", "quit-in-review", "duplicates", "failed-schema-error"],
)  # fmt: skip
def test_run_ended_counts(capsys, tmp_path, monkeypatch, fake_ai, reply, typed, outcome, expected):
    """SPEC 9: run_ended always carries all nine counts, filled as far as the run got."""
    fake_ai.reply_text = reply
    out = tmp_path / "t.csv"
    run(capsys, monkeypatch, out, *typed)
    end = read_log(out)[-1]

    assert (end["event"], end["outcome"], end["counts"]) == ("run_ended", outcome, expected)
    if outcome == "exported":
        assert len(read_export(out)) == end["counts"]["exported_rows"]


def test_run_ended_counts_for_an_input_error(capsys, tmp_path, monkeypatch):
    """SPEC 9: a run that fails at loading ends with every count at zero."""
    out = tmp_path / "t.csv"
    code, _, _ = run(capsys, monkeypatch, out, ticket=FIXTURES / "ticket_empty.txt")

    assert code == cli.EXIT_INPUT_ERROR
    assert read_log(out)[-1]["counts"] == counts()


def test_run_ended_counts_after_an_unexpected_error(capsys, tmp_path, monkeypatch, fake_ai):
    """SPEC 9: an unexpected error after review still ends the log with run_ended failed and the
    counts so far (written by main's last-resort handler)."""
    fake_ai.reply_text = VALID

    def broken_export(*args, **kwargs):
        raise RuntimeError("unexpected")

    monkeypatch.setattr(cli, "export", broken_export)
    out = tmp_path / "t.csv"
    with pytest.raises(RuntimeError):
        run(capsys, monkeypatch, out, "accept", "reject", "accept", "finish")
    end = read_log(out)[-1]

    assert (end["event"], end["outcome"]) == ("run_ended", "failed")
    assert end["counts"] == counts(tests_suggested=2, uncovered_suggested=1, accepted=2, rejected=1)
