"""Stage 4 tests: C5 (review.py) and its wiring in cli.py.

Every review is scripted. review() is called with a fake terminal (Terminal below); runs through
main() read their answers from a fake sys.stdin. AI responses are saved fixtures, given to C4
directly or served by the fake client in conftest.py: no network calls.
"""

import io
import json
from pathlib import Path

import pytest

from impact_check import cli
from impact_check.cli import load_library, load_ticket, main
from impact_check.evidence import check_evidence
from impact_check.review import ReviewQuit, _Session, review
from impact_check.run_record import RunRecord, log_path_for

FIXTURES = (Path(__file__).parent / "fixtures").resolve()
TICKET = FIXTURES / "ticket_valid.txt"
LIBRARY = FIXTURES / "library_valid.csv"


def raw(name):
    return (FIXTURES / "ai_responses" / name).read_text(encoding="utf-8")


# valid.json:         TC-02 (likely, update), TC-01 (possibly, update), U1. Nothing removed.
# review_session.json: TC-02 (likely, retire), TC-03 (possibly, update), U1.
#                     Removed: TC-01 (step quote not found), TC-07 (unknown test ID), U2 (ticket quote not found).
# all_removed.json:   no test item survives; U1. Removed: TC-99 (unknown test ID), TC-01 (ticket quote not found).
VALID = raw("valid.json")
SESSION = raw("review_session.json")
ALL_REMOVED = raw("all_removed.json")

TEST_OPTIONS = "accept (a) / reject (r) / change (c) / add <test id> / quit (q)"
UNCOVERED_OPTIONS = "accept (a) / reject (r) / add <test id> / quit (q)"
TC02_PROMPT = f"Decision for TC-02 [{TEST_OPTIONS}]: "
U1_PROMPT = f"Decision for U1 [{UNCOVERED_OPTIONS}]: "
FINAL_PROMPT = "Add a test or finish [finish / add <test id> / quit (q)]: "
FINAL_STATUSES = ("accepted", "accepted with changed action", "rejected", "added by reviewer")


def action_prompt(test_id):
    return f"Action for {test_id} [update / retire / quit (q)]: "


class Terminal:
    """A scripted terminal for review(). read() answers each prompt with the next line; prompts,
    answers and output all go to the screen, as a real terminal shows them. After the last line,
    read() raises EOFError (end of input).
    """

    def __init__(self, *lines):
        self.lines = list(lines)
        self.prompts = []
        self.screen = []

    def read(self, prompt):
        self.prompts.append(prompt)
        self.screen.append(prompt)
        if not self.lines:
            raise EOFError
        line = self.lines.pop(0)
        self.screen.append(line + "\n")  # the terminal echoes what was typed
        return line

    def write(self, text):
        self.screen.append(text + "\n")

    @property
    def lines_shown(self):
        return "".join(self.screen).splitlines()


def start(tmp_path, reply):
    """Run C4 on a saved AI response; return (result, tests, record) ready for review()."""
    tests = load_library(LIBRARY)
    record = RunRecord("test-run", tmp_path / "t.log.jsonl")
    result = check_evidence(reply, load_ticket(TICKET), tests, record)
    return result, tests, record


def session(tmp_path, reply, *typed):
    """Review a saved AI response with these lines typed; return (items, terminal, log events)."""
    result, tests, record = start(tmp_path, reply)
    terminal = Terminal(*typed)
    items = review(result, tests, record, read=terminal.read, write=terminal.write)
    return items, terminal, read_log(record.log_path)


def read_log(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines()]


def review_events(log):
    """The decision and added events, without time and run_id."""
    return [
        {key: value for key, value in event.items() if key not in ("time", "run_id")}
        for event in log
        if event["event"] in ("decision", "added")
    ]


def run(capsys, tmp_path, monkeypatch, *typed, stdin=None):
    """Run impact-check on the fixture inputs with these lines typed at the review prompts.
    Returns (exit code, stdout, stderr, log events).
    """
    monkeypatch.setattr("sys.stdin", stdin or io.StringIO("".join(line + "\n" for line in typed)))
    out = tmp_path / "t.csv"
    code = main(["--ticket", str(TICKET), "--library", str(LIBRARY), "--out", str(out)])
    captured = capsys.readouterr()
    return code, captured.out, captured.err, read_log(log_path_for(out))


class CtrlC:
    """A keyboard on which the reviewer types these lines, then presses Ctrl+C."""

    def __init__(self, *lines):
        self.lines = list(lines)

    def readline(self):
        if self.lines:
            return self.lines.pop(0) + "\n"
        raise KeyboardInterrupt


# --- NFR-05: what is shown --------------------------------------------------------------------


def test_items_shown_in_order_with_the_nfr05_layout(tmp_path):
    """NFR-05, SPEC 7: likely, possibly, then uncovered, then the removed list. Each item on
    consecutive lines with a blank line between items. First line: test ID, title, group, action,
    automation file (blank shows as "none"); then the reason, the ticket quote, and each step quote
    on its own line. An uncovered item: its ID and the ticket quote only.
    """
    _, terminal, _ = session(tmp_path, VALID, "accept", "accept", "accept", "finish")

    assert terminal.lines_shown == [
        "",
        "TC-02 | Account locks after failed login attempts | group: likely | action: update | automation: none",
        "Reason: Lockout now comes after three attempts and lasts 30 minutes, not five attempts and 15 minutes.",
        "Ticket quote: After three failed login attempts in a row, the account is locked for 30 minutes.",
        "Step quote: Enter an incorrect password five times in a row.",
        'Step quote: Verify the message "Your account is locked for 15 minutes" is displayed.',
        TC02_PROMPT + "accept",
        "TC-02: accepted (final action: update)",
        "",
        "TC-01 | Log in with valid credentials | group: possibly | action: update"
        " | automation: tests/e2e/test_login.py",
        "Reason: Valid logins use the same login page, but the test never fails an attempt.",
        "Ticket quote: The message on the login page changes",
        "Step quote: Open the TaskTrail login page.",
        f"Decision for TC-01 [{TEST_OPTIONS}]: accept",
        "TC-01: accepted (final action: update)",
        "",
        "U1 | uncovered",
        "Ticket quote: Users can't reset their password while the account is locked.",
        U1_PROMPT + "accept",
        "U1: accepted",
        "",
        "Removed by the evidence check: none",
        FINAL_PROMPT + "finish",
    ]


def test_reason_is_shown_in_full(tmp_path):
    """NFR-05: a reason is shown as the AI wrote it and never cut, even past the 25-word limit."""
    response = json.loads(VALID)
    long_reason = " ".join(f"word{n}" for n in range(1, 41))  # 40 words
    response["affected_tests"][1]["reason"] = long_reason  # TC-02
    _, terminal, _ = session(tmp_path, json.dumps(response), "accept", "accept", "accept", "finish")

    assert f"Reason: {long_reason}" in terminal.lines_shown


def test_line_breaks_in_quotes_are_shown_on_one_line(tmp_path):
    """NFR-05: a quote with line breaks, tabs or runs of spaces is shown on one line (each step quote
    on its own line), with each run of whitespace as one space. Nothing else changes."""
    _, terminal, _ = session(tmp_path, raw("whitespace.json"), "accept", "accept", "finish")
    lines = terminal.lines_shown

    assert "Ticket quote: the account is locked for 30 minutes. The message on the login page" in lines
    assert "Step quote: Enter an incorrect password five times in a row." in lines
    assert 'Step quote: Verify the message "Your account is locked for 15 minutes" is displayed.' in lines
    assert "Ticket quote: Users can't reset their password" in lines


def test_removed_list_is_shown_after_the_last_item(tmp_path):
    """SPEC 7: after the last item, the removed list: test ID, the title if the ID is in the library,
    and the removal reason. A removed uncovered item shows its item ID. The AI's reasons and quotes
    for removed items are not shown.
    """
    _, terminal, _ = session(tmp_path, SESSION, "accept", "accept", "accept", "finish")
    lines = terminal.lines_shown
    start_of_list = lines.index("Removed by the evidence check:")

    assert start_of_list > lines.index("U1: accepted")  # after the last item's decision
    assert lines[start_of_list:] == [
        "Removed by the evidence check:",
        "TC-01 | Log in with valid credentials | step quote not found",
        "TC-07 | not in the library | unknown test ID",
        "U2 | uncovered | ticket quote not found",
        FINAL_PROMPT + "finish",
    ]
    shown = "\n".join(lines)
    for hidden in ("Valid logins use the same login page", "Open the login page.", "Forgot password", "Admins can"):
        assert hidden not in shown


# --- FR-07: decisions -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("typed", "status", "final_action"),
    [
        ("accept", "accepted", "update"),
        ("reject", "rejected", ""),
        ("change", "accepted with changed action", "retire"),
    ],
)
def test_test_item_decision(tmp_path, typed, status, final_action):
    """FR-07, SPEC 7: accept keeps the suggested action; reject leaves no final action; change
    accepts the item with the other action. The decision is logged as item_id, status, final_action.
    """
    items, terminal, log = session(tmp_path, VALID, typed, "accept", "accept", "finish")
    tc02 = items[0]

    assert (tc02.item_id, tc02.status, tc02.final_action) == ("TC-02", status, final_action)
    assert tc02.action == "update"  # the AI's suggestion is kept as it was
    assert review_events(log)[0] == {
        "event": "decision",
        "item_id": "TC-02",
        "status": status,
        "final_action": final_action,
    }


def test_change_turns_retire_into_update(tmp_path):
    """FR-07, SPEC 7: change works both ways: a suggested retire becomes update."""
    items, _, _ = session(tmp_path, SESSION, "change", "reject", "accept", "finish")

    assert (items[0].item_id, items[0].action) == ("TC-02", "retire")
    assert (items[0].status, items[0].final_action) == ("accepted with changed action", "update")


@pytest.mark.parametrize(("typed", "status"), [("accept", "accepted"), ("reject", "rejected")])
def test_uncovered_item_takes_accept_or_reject(tmp_path, typed, status):
    """FR-07, SPEC 7: an uncovered item takes accept or reject. It has no action, so change is
    refused and the question is asked again; the final action stays empty."""
    items, terminal, log = session(tmp_path, VALID, "accept", "accept", "change", typed, "finish")
    u1 = items[2]

    assert (u1.item_id, u1.kind, u1.status, u1.final_action) == ("U1", "uncovered", status, "")
    assert f"Type one of: {UNCOVERED_OPTIONS}" in terminal.lines_shown
    assert terminal.prompts.count(U1_PROMPT) == 2
    assert review_events(log)[-1] == {"event": "decision", "item_id": "U1", "status": status, "final_action": ""}


def test_unknown_command_asks_again_and_commands_ignore_case(tmp_path):
    """FR-07: anything that is not a command for this prompt is refused and the question asked again.
    Commands ignore case and surrounding spaces; a command that takes no argument refuses one."""
    items, terminal, _ = session(tmp_path, VALID, "maybe", "", "accept TC-02", "  ACCEPT  ", "Reject", "accept", "finish")

    assert terminal.prompts.count(TC02_PROMPT) == 4
    assert terminal.lines_shown.count(f"Type one of: {TEST_OPTIONS}") == 3
    assert [item.status for item in items] == ["accepted", "rejected", "accepted"]


def test_one_letter_shortcuts(tmp_path):
    """FR-07: a, r, c and q work like accept, reject, change and quit, in either case. A shortcut
    for a command that does not apply at a prompt is refused like the full word."""
    result, tests, record = start(tmp_path, VALID)
    terminal = Terminal("R", "c", "c", "a", "a", "q")  # TC-02, TC-01, U1 (c refused), U1, final (a refused), final

    with pytest.raises(ReviewQuit, match="quit"):
        review(result, tests, record, read=terminal.read, write=terminal.write)
    assert [(item.item_id, item.status, item.final_action) for item in result.items] == [
        ("TC-02", "rejected", ""),
        ("TC-01", "accepted with changed action", "retire"),
        ("U1", "accepted", ""),
    ]
    assert terminal.prompts.count(U1_PROMPT) == 2
    assert terminal.prompts.count(FINAL_PROMPT) == 2


# --- SPEC 7: adding tests ---------------------------------------------------------------------


def test_add_a_test_from_the_removed_list(tmp_path):
    """SPEC 7: a removed test that is in the library can be added after the removed list is shown.
    The reviewer chooses its action; it gets status "added by reviewer", with title and automation
    file from the library and none of the AI's failed evidence. added, then decision, are logged.
    """
    items, terminal, log = session(tmp_path, SESSION, "accept", "accept", "accept", "add TC-01", "retire", "finish")
    added = items[-1]

    assert terminal.prompts[-3:] == [FINAL_PROMPT, action_prompt("TC-01"), FINAL_PROMPT]
    assert (added.item_id, added.kind, added.test_id) == ("TC-01", "added", "TC-01")
    assert (added.status, added.final_action) == ("added by reviewer", "retire")
    assert (added.title, added.automation_file) == ("Log in with valid credentials", "tests/e2e/test_login.py")
    assert (added.reason, added.ticket_quote, added.step_quotes) == ("", "", [])
    assert "TC-01: added by reviewer (final action: retire)" in terminal.lines_shown
    assert review_events(log)[-2:] == [
        {"event": "added", "test_id": "TC-01"},
        {"event": "decision", "item_id": "TC-01", "status": "added by reviewer", "final_action": "retire"},
    ]


def test_add_a_library_test_that_was_not_suggested_at_an_item_prompt(tmp_path):
    """SPEC 7: add <test id> works at any prompt. TC-03 was never suggested; it is added at the first
    item's prompt (manual automation file shows as its library value), then that item is asked again."""
    items, terminal, _ = session(tmp_path, VALID, "add TC-03", "update", "reject", "accept", "accept", "finish")

    assert terminal.prompts[:3] == [TC02_PROMPT, action_prompt("TC-03"), TC02_PROMPT]
    assert [(item.item_id, item.status) for item in items] == [
        ("TC-02", "rejected"),
        ("TC-01", "accepted"),
        ("U1", "accepted"),
        ("TC-03", "added by reviewer"),
    ]
    assert (items[-1].title, items[-1].automation_file) == ("Create a project", "tests/e2e/test_projects.py")


@pytest.mark.parametrize(
    ("typed", "message"),
    [
        ("add TC-99", "Cannot add TC-99: it is not in the library."),
        ("add tc-02", "Cannot add tc-02: it is not in the library."),  # test IDs keep their case
        ("add TC-02", "Cannot add TC-02: it is already in the list."),
        ("add", "Type add followed by a test ID."),
    ],
    ids=["unknown-id", "wrong-case", "already-listed", "no-id"],
)
def test_refused_add_asks_again(tmp_path, typed, message):
    """SPEC 7: an added test must be in the library and not already in the main list; otherwise the
    add is refused, nothing is logged, and the same question is asked again."""
    items, terminal, log = session(tmp_path, VALID, "accept", "accept", "accept", typed, "finish")

    assert message in terminal.lines_shown
    assert terminal.prompts[-2:] == [FINAL_PROMPT, FINAL_PROMPT]
    assert not any(event["event"] == "added" for event in log)
    assert len(items) == 3


def test_a_rejected_or_already_added_test_cannot_be_added(tmp_path):
    """SPEC 7: "already in the main list" covers a rejected item (decisions are final) and a test
    added earlier in the same review."""
    _, terminal, log = session(
        tmp_path, VALID, "reject", "accept", "accept", "add TC-02", "add TC-03", "update", "add TC-03", "finish"
    )

    assert "Cannot add TC-02: it is already in the list." in terminal.lines_shown
    assert terminal.lines_shown.count("Cannot add TC-03: it is already in the list.") == 1
    assert [event for event in review_events(log) if event["event"] == "added"] == [{"event": "added", "test_id": "TC-03"}]


# --- NFR-04: one final status per item ----------------------------------------------------------


def test_every_item_ends_with_exactly_one_status(tmp_path):
    """NFR-04: after a review every item in the main list has one final status, never "suggested",
    and the log holds exactly one decision per item."""
    items, _, log = session(tmp_path, SESSION, "change", "reject", "add TC-01", "update", "accept", "finish")

    assert [(item.item_id, item.kind, item.status, item.final_action) for item in items] == [
        ("TC-02", "test", "accepted with changed action", "update"),
        ("TC-03", "test", "rejected", ""),
        ("U1", "uncovered", "accepted", ""),
        ("TC-01", "added", "added by reviewer", "update"),
    ]
    assert all(item.status in FINAL_STATUSES for item in items)
    decided = [event["item_id"] for event in log if event["event"] == "decision"]
    assert sorted(decided) == sorted(item.item_id for item in items)  # one decision each, no more


def test_a_decision_cannot_be_changed(tmp_path):
    """SPEC 7, NFR-04: decisions are final within a run. A second status change is refused."""
    result, tests, record = start(tmp_path, VALID)
    terminal = Terminal()
    review_session = _Session(result.items, tests, record, terminal.read, terminal.write)
    item = result.items[0]
    review_session.set_status(item, "accepted", "update")

    with pytest.raises(ValueError, match="already has a decision"):
        review_session.set_status(item, "rejected", "")
    assert (item.status, item.final_action) == ("accepted", "update")


def test_decision_and_added_events_hold_no_text(tmp_path):
    """NFR-10, I4: a decision event holds only item_id, status and final_action, and an added event
    only test_id. No reason, quote or title reaches the log."""
    _, _, log = session(tmp_path, SESSION, "change", "reject", "accept", "add TC-01", "retire", "finish")
    base = {"time", "run_id", "event"}

    assert [event["event"] for event in log if event["event"] in ("decision", "added")] == [
        "decision", "decision", "decision", "added", "decision",
    ]
    for event in log:
        if event["event"] == "decision":
            assert set(event) == base | {"item_id", "status", "final_action"}
        elif event["event"] == "added":
            assert set(event) == base | {"test_id"}

    response = json.loads(SESSION)
    texts = [test["reason"] for test in response["affected_tests"]]
    texts += [test["ticket_quote"] for test in response["affected_tests"]]
    texts += [quote for test in response["affected_tests"] for quote in test["step_quotes"]]
    texts += [item["ticket_quote"] for item in response["uncovered"]]
    texts += [test.title for test in load_library(LIBRARY)]
    log_text = (tmp_path / "t.log.jsonl").read_text(encoding="utf-8")
    for text in texts:
        assert text not in log_text and json.dumps(text)[1:-1] not in log_text


# --- Quit, Ctrl+C, end of input (through main) ---------------------------------------------------


@pytest.mark.parametrize(
    ("typed", "decisions"),
    [
        (["quit"], 0),
        (["accept", "QUIT"], 1),
        (["accept", "accept", "quit"], 2),
        (["accept", "accept", "accept", "add TC-03", "quit"], 3),
        (["accept", "accept", "accept", "quit"], 3),
        (["accept", "q"], 1),
    ],
    ids=["first-item", "second-item", "uncovered-item", "action-prompt", "add-or-finish-prompt", "shortcut-q"],
)
def test_quit_at_any_prompt_exits_3_without_export(capsys, tmp_path, monkeypatch, fake_ai, typed, decisions):
    """FR-07, SPEC 1: quit at any prompt stops the review: a message, no export, run_ended outcome
    quit, exit 3. Decisions made before quitting stay in the log; a test being added is not added."""
    fake_ai.reply_text = VALID
    code, stdout, _, log = run(capsys, tmp_path, monkeypatch, *typed)

    assert code == cli.EXIT_QUIT
    assert "Review stopped (quit): nothing exported." in stdout
    assert sum(event["event"] == "decision" for event in log) == decisions
    assert not any(event["event"] == "added" for event in log)
    assert (log[-1]["event"], log[-1]["outcome"], log[-1]["counts"]) == ("run_ended", "quit", {})
    assert [path.name for path in tmp_path.iterdir()] == ["t.log.jsonl"]  # no export


def test_end_of_input_quits(capsys, tmp_path, monkeypatch, fake_ai):
    """FR-07: end of input at a prompt is a quit: a message naming it, no traceback, no export,
    run_ended outcome quit, exit 3."""
    fake_ai.reply_text = VALID
    code, stdout, stderr, log = run(capsys, tmp_path, monkeypatch, stdin=io.StringIO("accept\n"))

    assert code == cli.EXIT_QUIT
    assert "Review stopped (end of input): nothing exported." in stdout
    assert "Traceback" not in stderr
    assert [event["event"] for event in log][-2:] == ["decision", "run_ended"]
    assert log[-1]["outcome"] == "quit"
    assert not (tmp_path / "t.csv").exists()


def interrupt(*args, **kwargs):
    raise KeyboardInterrupt


@pytest.mark.parametrize(
    ("point", "logged_before"),
    [
        ("loading", None),
        ("waiting-for-the-ai", ["run_started"]),
        ("review-prompt", ["run_started", "ai_response", "candidate", "candidate", "decision"]),
    ],
)
def test_ctrl_c_at_any_point_quits(capsys, tmp_path, monkeypatch, fake_ai, point, logged_before):
    """SPEC 7: Ctrl+C at any point of the run, including while waiting for the AI, stops it: a
    message, no traceback, no export, run_ended outcome quit once the log exists, exit 3."""
    fake_ai.reply_text = VALID
    if point == "loading":
        monkeypatch.setattr(cli, "load_library", interrupt)
    elif point == "waiting-for-the-ai":
        fake_ai.error = KeyboardInterrupt()  # raised from inside the (fake) API call
    else:
        monkeypatch.setattr("sys.stdin", CtrlC("accept"))
    out = tmp_path / "t.csv"
    code = main(["--ticket", str(TICKET), "--library", str(LIBRARY), "--out", str(out)])
    captured = capsys.readouterr()

    assert code == cli.EXIT_QUIT
    assert "Run stopped (Ctrl+C): nothing exported." in captured.out
    assert "Traceback" not in captured.err
    assert not out.exists()
    if logged_before is None:
        assert not log_path_for(out).exists()  # Ctrl+C came before the first log line: no log to end
    else:
        log = read_log(log_path_for(out))
        assert [event["event"] for event in log] == logged_before + ["run_ended"]
        assert (log[-1]["outcome"], log[-1]["counts"]) == ("quit", {})


# --- Output encoding (through main) ----------------------------------------------------------------


@pytest.mark.parametrize("stream", ["stdout", "stderr"])
def test_redirected_output_is_utf8_and_cannot_crash(tmp_path, monkeypatch, fake_ai, stream):
    """Output is written as UTF-8 with errors replaced. The streams start the way Windows sets them
    up for redirected output: the local code page (cp1252), strict. Text outside cp1252 (from the AI
    on stdout, or in a file name on stderr) and an unencodable lone surrogate must not crash the run.
    """
    buffers = {"stdout": io.BytesIO(), "stderr": io.BytesIO()}
    wrappers = [io.TextIOWrapper(buffer, encoding="cp1252", errors="strict") for buffer in buffers.values()]
    monkeypatch.setattr("sys.stdout", wrappers[0])
    monkeypatch.setattr("sys.stderr", wrappers[1])
    out = tmp_path / "t.csv"
    if stream == "stdout":  # review prints an AI reason
        response = json.loads(VALID)
        response["affected_tests"][1]["reason"] = "Lockout → 3 attempts ✓ 日本語 \udce9"
        fake_ai.reply_text = json.dumps(response)
        code = main(["--ticket", str(TICKET), "--library", str(LIBRARY), "--out", str(out)])
        expected, expected_code = "Reason: Lockout → 3 attempts ✓ 日本語 ?", cli.EXIT_QUIT
    else:  # an input error names a ticket file
        code = main(["--ticket", str(tmp_path / "チケット.txt"), "--library", str(LIBRARY), "--out", str(out)])
        expected, expected_code = "チケット.txt", cli.EXIT_INPUT_ERROR
    for wrapper in wrappers:
        wrapper.flush()

    assert code == expected_code
    assert expected in buffers[stream].getvalue().decode("utf-8")  # strict decode: the bytes are UTF-8


# --- Wiring: the end of review (through main) -------------------------------------------------------


def test_every_item_decided_reaches_the_stage5_stop(capsys, tmp_path, monkeypatch, fake_ai):
    """SPEC 7: when every item has a decision the run goes on to export. Until Stage 5 that is a stop:
    "Export is not built yet", run_ended outcome failed, exit 2, no export."""
    fake_ai.reply_text = VALID
    code, _, stderr, log = run(capsys, tmp_path, monkeypatch, "accept", "change", "reject", "finish")

    assert code == cli.EXIT_AI_ERROR  # Stage 5 replaces this stop with the export
    assert "Export is not built yet" in stderr
    assert [event["event"] for event in log] == [
        "run_started", "ai_response", "candidate", "candidate", "decision", "decision", "decision", "run_ended",
    ]
    assert log[-1]["outcome"] == "failed"
    assert [path.name for path in tmp_path.iterdir()] == ["t.log.jsonl"]


def test_empty_result_flow(capsys, tmp_path, monkeypatch, fake_ai):
    """SPEC 6 rule 8, SPEC 7: with nothing suggested, review shows "No affected tests found" and the
    (empty) removed list, and the reviewer can still add a library test and finish."""
    fake_ai.reply_text = raw("empty_result.json")
    code, stdout, stderr, log = run(capsys, tmp_path, monkeypatch, "add TC-02", "update", "finish")
    lines = stdout.splitlines()

    assert code == cli.EXIT_AI_ERROR  # every item decided: the Stage 5 stop
    assert "Export is not built yet" in stderr
    assert lines.index("No affected tests found") < lines.index("Removed by the evidence check: none")
    assert review_events(log) == [
        {"event": "added", "test_id": "TC-02"},
        {"event": "decision", "item_id": "TC-02", "status": "added by reviewer", "final_action": "update"},
    ]


def test_no_test_items_then_uncovered_and_removed(tmp_path):
    """SPEC 6 rule 8, SPEC 7: "No affected tests found" comes where the test items would be; uncovered
    items and the removed list still follow."""
    _, terminal, _ = session(tmp_path, ALL_REMOVED, "accept", "finish")

    assert terminal.lines_shown[:4] == ["", "No affected tests found", "", "U1 | uncovered"]
    assert "TC-99 | not in the library | unknown test ID" in terminal.lines_shown
    assert "TC-01 | Log in with valid credentials | ticket quote not found" in terminal.lines_shown


class BreakLogThenType:
    """A keyboard that, at the first prompt, puts a folder where the run log was (so it can no
    longer be written) and then types the given line."""

    def __init__(self, log, line):
        self.log, self.line = log, line

    def readline(self):
        self.log.unlink()
        self.log.mkdir()
        return self.line + "\n"


def test_log_failure_during_review_exits_1(capsys, tmp_path, monkeypatch, fake_ai):
    """I4, SPEC 9: if the run log cannot be written during review (here at the first decision), the
    run stops with a message naming the log path: no traceback, no export, exit 1."""
    fake_ai.reply_text = VALID
    out = tmp_path / "t.csv"
    log = log_path_for(out)
    monkeypatch.setattr("sys.stdin", BreakLogThenType(log, "accept"))
    code = main(["--ticket", str(TICKET), "--library", str(LIBRARY), "--out", str(out)])
    stderr = capsys.readouterr().err

    assert code == cli.EXIT_INPUT_ERROR
    assert f"Error: cannot write the run log {log}" in stderr
    assert "Traceback" not in stderr
    assert not out.exists()
