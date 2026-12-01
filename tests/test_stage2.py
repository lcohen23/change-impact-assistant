"""Stage 2 tests: C4 (evidence.py) with saved fake AI responses. No network calls.

Every fake response in tests/fixtures/ai_responses/ is written against the small fixture
ticket (ticket_valid.txt) and library (library_valid.csv), never against data/.
"""

import json
import re
from pathlib import Path

import pytest

from impact_check.cli import load_library, load_ticket
from impact_check.evidence import NO_AFFECTED_TESTS, SchemaError, check_evidence, normalize
from impact_check.models import ReviewItem
from impact_check.run_record import RunRecord

FIXTURES = (Path(__file__).parent / "fixtures").resolve()
RESPONSES = FIXTURES / "ai_responses"
TICKET = load_ticket(FIXTURES / "ticket_valid.txt")
TESTS = load_library(FIXTURES / "library_valid.csv")
LIBRARY = {test.id: test for test in TESTS}


def raw(name):
    """Return a saved fake AI response exactly as text."""
    return (RESPONSES / name).read_text(encoding="utf-8")


def read_events(log):
    """Return the log lines as dicts without time and run_id ([] if nothing was logged)."""
    if not log.exists():
        return []
    events = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    return [{key: value for key, value in e.items() if key not in ("time", "run_id")} for e in events]


def check(tmp_path, text):
    """Run C4 on raw response text; return (result, log events)."""
    log = tmp_path / "t.log.jsonl"
    result = check_evidence(text, TICKET, TESTS, RunRecord("run-1", log))
    return result, read_events(log)


def item_ids(result):
    return [item.item_id for item in result.items]


def removed(result):
    return [(item.item_id, item.test_id, item.reason) for item in result.removed]


# --- Valid response ----------------------------------------------------------------


def test_valid_response(tmp_path):
    """NFR-03, FR-05: a valid response gives ReviewItems in review order, all "suggested", nothing removed."""
    result, events = check(tmp_path, raw("valid.json"))

    assert result.items == [
        ReviewItem(
            item_id="TC-02",
            kind="test",
            test_id="TC-02",
            group="likely",
            action="update",
            reason="Lockout now comes after three attempts and lasts 30 minutes, not five attempts and 15 minutes.",
            ticket_quote="After three failed login attempts in a row, the account is locked for 30 minutes.",
            step_quotes=[
                "Enter an incorrect password five times in a row.",
                'Verify the message "Your account is locked for 15 minutes" is displayed.',
            ],
            title="Account locks after failed login attempts",
            automation_file="none",
            verified_step_count=2,
            status="suggested",
        ),
        ReviewItem(
            item_id="TC-01",
            kind="test",
            test_id="TC-01",
            group="possibly",
            action="update",
            reason="Valid logins use the same login page, but the test never fails an attempt.",
            ticket_quote="The message on the login page changes",
            step_quotes=["Open the TaskTrail login page."],
            title="Log in with valid credentials",
            automation_file="tests/e2e/test_login.py",
            verified_step_count=1,
            status="suggested",
        ),
        ReviewItem(
            item_id="U1",
            kind="uncovered",
            ticket_quote="Users can't reset their password while the account is locked.",
            status="suggested",
        ),
    ]
    assert result.removed == []
    assert result.message == ""
    assert events == [
        {"event": "candidate", "test_id": "TC-01", "group": "possibly", "action": "update"},
        {"event": "candidate", "test_id": "TC-02", "group": "likely", "action": "update"},
    ]


def test_title_and_automation_file_come_from_the_library(tmp_path):
    """FR-05, SPEC 3: title and automation_file are copied from the TestCase; a blank automation_file becomes "none".

    The AI cannot supply them: a response that sends title or automation_file fails the schema
    check (see the ai-sends-title and ai-sends-automation-file cases below).
    """
    result, _ = check(tmp_path, raw("valid.json"))
    by_id = {item.item_id: item for item in result.items}

    assert by_id["TC-01"].title == LIBRARY["TC-01"].title
    assert by_id["TC-01"].automation_file == LIBRARY["TC-01"].automation_file == "tests/e2e/test_login.py"
    assert by_id["TC-02"].title == LIBRARY["TC-02"].title
    assert LIBRARY["TC-02"].automation_file == ""
    assert by_id["TC-02"].automation_file == "none"


# --- Schema check (SPEC 5) -------------------------------------------------------------


def mutate(change):
    """Return valid.json with one change applied, as raw text."""
    response = json.loads(raw("valid.json"))
    change(response)
    return json.dumps(response)


def first(response):
    return response["affected_tests"][0]


STEP_QUOTES_RULE = "affected_tests item 1 step_quotes must be a non-empty list of strings"

SCHEMA_FAILURES = [
    pytest.param(raw("not_json_fenced.txt"), "response is not valid JSON", id="not-json-code-fence"),
    pytest.param("No tests are affected by this ticket.", "response is not valid JSON", id="not-json-prose"),
    pytest.param("", "response is not valid JSON", id="not-json-empty"),
    pytest.param("[]", "response must be an object", id="top-level-list"),
    pytest.param(mutate(lambda r: r.pop("uncovered")), "response is missing key: uncovered", id="missing-top-key"),
    pytest.param(mutate(lambda r: r.update(notes="")), "response has unexpected key: notes", id="extra-top-key"),
    pytest.param(mutate(lambda r: r.update(affected_tests={})), "affected_tests must be a list", id="tests-not-list"),
    pytest.param(mutate(lambda r: r.update(uncovered=None)), "uncovered must be a list", id="uncovered-not-list"),
    pytest.param(
        mutate(lambda r: r["affected_tests"].append("TC-03")),
        "affected_tests item 3 must be an object",
        id="item-not-object",
    ),
    pytest.param(
        mutate(lambda r: first(r).pop("reason")), "affected_tests item 1 is missing key: reason", id="missing-item-key"
    ),
    pytest.param(
        mutate(lambda r: first(r).update(confidence=0.9)),
        "affected_tests item 1 has unexpected key: confidence",
        id="extra-item-key",
    ),
    pytest.param(
        mutate(lambda r: first(r).update(title="Made-up title")),
        "affected_tests item 1 has unexpected key: title",
        id="ai-sends-title",
    ),
    pytest.param(
        mutate(lambda r: first(r).update(automation_file="tests/e2e/fake.py")),
        "affected_tests item 1 has unexpected key: automation_file",
        id="ai-sends-automation-file",
    ),
    pytest.param(
        mutate(lambda r: first(r).update(test_id=1)), "affected_tests item 1 test_id must be a string", id="id-not-string"
    ),
    pytest.param(
        mutate(lambda r: first(r).update(reason=None)), "affected_tests item 1 reason must be a string", id="reason-null"
    ),
    pytest.param(
        mutate(lambda r: first(r).update(ticket_quote=["x"])),
        "affected_tests item 1 ticket_quote must be a string",
        id="ticket-quote-not-string",
    ),
    pytest.param(
        mutate(lambda r: first(r).update(group="maybe")),
        "affected_tests item 1 group must be likely or possibly",
        id="group-invalid",
    ),
    pytest.param(
        mutate(lambda r: first(r).update(group="Likely")),
        "affected_tests item 1 group must be likely or possibly",
        id="group-wrong-case",
    ),
    pytest.param(
        mutate(lambda r: first(r).update(action="delete")),
        "affected_tests item 1 action must be update or retire",
        id="action-invalid",
    ),
    pytest.param(
        mutate(lambda r: r["affected_tests"][1].update(action="delete")),
        "affected_tests item 2 action must be update or retire",
        id="bad-item-after-a-good-one",
    ),
    pytest.param(mutate(lambda r: first(r).update(step_quotes=[])), STEP_QUOTES_RULE, id="step-quotes-empty"),
    pytest.param(
        mutate(lambda r: first(r).update(step_quotes="Open the TaskTrail login page.")),
        STEP_QUOTES_RULE,
        id="step-quotes-not-list",
    ),
    pytest.param(
        mutate(lambda r: first(r).update(step_quotes=["Open the TaskTrail login page.", 3])),
        STEP_QUOTES_RULE,
        id="step-quote-not-string",
    ),
    pytest.param(
        mutate(lambda r: r["uncovered"][0].pop("ticket_quote")),
        "uncovered item 1 is missing key: ticket_quote",
        id="uncovered-missing-key",
    ),
    pytest.param(
        mutate(lambda r: r["uncovered"][0].update(reason="")),
        "uncovered item 1 has unexpected key: reason",
        id="uncovered-extra-key",
    ),
    pytest.param(
        mutate(lambda r: r["uncovered"][0].update(ticket_quote=None)),
        "uncovered item 1 ticket_quote must be a string",
        id="uncovered-quote-null",
    ),
]


@pytest.mark.parametrize(("response", "problem"), SCHEMA_FAILURES)
def test_schema_failure_raises_schema_error_and_logs_nothing(tmp_path, response, problem):
    """I2 (SPEC 5): anything but the exact schema raises SchemaError naming the problem.
    Nothing is logged and no partial result is returned, even when earlier items were valid.
    """
    log = tmp_path / "t.log.jsonl"
    with pytest.raises(SchemaError, match=re.escape(problem)):
        check_evidence(response, TICKET, TESTS, RunRecord("run-1", log))
    assert not log.exists()


# --- Quote check: removals (SPEC 6 rules 2 to 4) -------------------------------------------


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("ticket_quote_not_found.json", [("TC-02", "TC-02", "ticket quote not found")]),
        # The first step quote is real; the second says 30 where the step says 15. The whole item goes.
        ("step_quote_not_found.json", [("TC-02", "TC-02", "step quote not found")]),
        # The quote is a real step, but of TC-01 and TC-02, not of TC-03.
        ("step_quote_other_test.json", [("TC-03", "TC-03", "step quote not found")]),
        ("unknown_test_id.json", [("TC-99", "TC-99", "unknown test ID")]),
        (
            "empty_quotes.json",
            [
                ("TC-01", "TC-01", "ticket quote not found"),  # ticket_quote ""
                ("TC-02", "TC-02", "step quote not found"),  # one step quote is whitespace only
                ("U1", "", "ticket quote not found"),  # uncovered ticket_quote ""
            ],
        ),
        # Matching is case-sensitive: 'click "log in".' is not 'Click "Log in".'
        ("case_differs.json", [("TC-01", "TC-01", "step quote not found")]),
    ],
    ids=[
        "ticket-quote-not-found",
        "step-quote-not-found",
        "step-quote-from-other-test",
        "unknown-test-id",
        "empty-quotes",
        "case-differs",
    ],
)
def test_failed_check_removes_the_whole_item(tmp_path, name, expected):
    """NFR-03 (SPEC 6 rules 2 to 4): a failed check removes the whole item with its reason and logs it."""
    result, events = check(tmp_path, raw(name))

    assert removed(result) == expected
    assert result.items == []
    assert events == [{"event": "removed", "item_id": i, "test_id": t, "reason": r} for i, t, r in expected]


def test_quote_spanning_two_numbered_steps_fails(tmp_path):
    """NFR-03: a step quote must sit inside one step; text running from step 1 into step 2 is not found."""
    quote = first(json.loads(raw("spanning_steps.json")))["step_quotes"][0]
    assert normalize(quote) in normalize(LIBRARY["TC-02"].steps)  # it WOULD match the whole steps cell

    result, _ = check(tmp_path, raw("spanning_steps.json"))
    assert removed(result) == [("TC-02", "TC-02", "step quote not found")]


# --- Quote check: matches (SPEC 6 rule 1) --------------------------------------------------


def test_normalize():
    """NFR-03 (SPEC 6 rule 1): quote marks are straightened and whitespace collapsed; case is kept."""
    assert normalize("  “Log  in”\n\tnow’s ‘it’ ") == "\"Log in\" now's 'it'"
    assert normalize("Log In") == "Log In"


def test_curly_quotes_and_apostrophes_match(tmp_path):
    """NFR-03 (SPEC 6 rule 1): curly and variant double quotes and apostrophes match the straight ones in the sources."""
    response = raw("curly_quotes.json")
    for mark in ("“", "”", "„", "’", "ʼ"):  # “ ” „ ’ ʼ
        assert mark in response  # the fixture really contains each mark

    result, _ = check(tmp_path, response)
    assert item_ids(result) == ["TC-01", "U1", "U2"]
    assert result.items[0].verified_step_count == 2
    assert result.removed == []


def test_extra_spaces_and_line_breaks_match(tmp_path):
    """NFR-03 (SPEC 6 rule 1): extra spaces, tabs and line breaks in a quote still match, and a ticket
    quote may run across a line break in the ticket.
    """
    assert "30 minutes.\nThe message" in TICKET.text  # the ticket quote below crosses this line break

    result, _ = check(tmp_path, raw("whitespace.json"))
    assert item_ids(result) == ["TC-02", "U1"]
    assert result.items[0].verified_step_count == 2
    assert result.removed == []


# --- Duplicates, ordering, uncovered, empty result -----------------------------------------


def test_duplicates_keep_the_first_and_log_the_repeat(tmp_path):
    """SPEC 6 rule 5: the first item for a test ID is the one checked and kept; later ones are dropped
    and logged as duplicates, even when the first one fails and a later one would pass.
    """
    result, events = check(tmp_path, raw("duplicates.json"))

    assert item_ids(result) == ["TC-02"]
    assert result.items[0].group == "likely"  # from the first TC-02, not the second
    assert removed(result) == [("TC-01", "TC-01", "ticket quote not found")]
    assert events == [
        {"event": "candidate", "test_id": "TC-02", "group": "likely", "action": "update"},
        {"event": "removed", "item_id": "TC-01", "test_id": "TC-01", "reason": "ticket quote not found"},
        {"event": "duplicate", "test_id": "TC-02"},
        {"event": "duplicate", "test_id": "TC-01"},
    ]


def test_order_within_a_group(tmp_path):
    """SPEC 6 rules 6 and 7: most distinct verified step quotes first, then test ID ascending."""
    result, _ = check(tmp_path, raw("order_within_group.json"))

    # TC-02 quotes the same step twice with different spacing: it counts once, ties with TC-01,
    # and sorts after it by test ID.
    assert [(i.item_id, i.verified_step_count) for i in result.items] == [("TC-03", 3), ("TC-01", 1), ("TC-02", 1)]


def test_likely_before_possibly_before_uncovered(tmp_path):
    """SPEC 6 rule 7, SPEC 7: likely items come before possibly items whatever their counts, then uncovered items."""
    result, _ = check(tmp_path, raw("order_groups.json"))

    assert [(i.item_id, i.group, i.verified_step_count) for i in result.items] == [
        ("TC-03", "likely", 1),
        ("TC-01", "possibly", 3),
        ("U1", "", 0),
    ]


def test_uncovered_item_without_its_quote_is_removed(tmp_path):
    """SPEC 6 rule 4: uncovered items are numbered U1, U2, ... in response order; one whose quote
    is not in the ticket is removed with reason "ticket quote not found".
    """
    result, events = check(tmp_path, raw("uncovered_removed.json"))

    assert item_ids(result) == ["TC-02", "U1", "U3"]
    assert removed(result) == [("U2", "", "ticket quote not found")]
    assert {"event": "removed", "item_id": "U2", "test_id": "", "reason": "ticket quote not found"} in events


@pytest.mark.parametrize(
    ("name", "items", "removed_ids"),
    [("empty_result.json", [], []), ("all_removed.json", ["U1"], ["TC-99", "TC-01"])],
    ids=["empty-response", "every-test-removed"],
)
def test_no_test_items_left_says_no_affected_tests_found(tmp_path, name, items, removed_ids):
    """SPEC 6 rule 8: with no test item left the result says "No affected tests found";
    uncovered items and the removed list are still returned.
    """
    result, _ = check(tmp_path, raw(name))

    assert result.message == NO_AFFECTED_TESTS == "No affected tests found"
    assert item_ids(result) == items
    assert [r.item_id for r in result.removed] == removed_ids


# --- NFR-10: the log -----------------------------------------------------------------------


@pytest.mark.parametrize(
    "name", ["valid.json", "duplicates.json", "empty_quotes.json", "uncovered_removed.json", "curly_quotes.json"]
)
def test_log_holds_no_quote_or_reason_text(tmp_path, name):
    """NFR-10: C4 logs only test IDs, item IDs, groups, actions and fixed removal reasons,
    never the AI's quotes or reasons.
    """
    response = json.loads(raw(name))
    ai_text = [u["ticket_quote"] for u in response["uncovered"]]
    for test in response["affected_tests"]:
        ai_text += [test["reason"], test["ticket_quote"], *test["step_quotes"]]

    _, events = check(tmp_path, raw(name))

    assert events
    listed = {
        "candidate": {"event", "test_id", "group", "action"},
        "removed": {"event", "item_id", "test_id", "reason"},
        "duplicate": {"event", "test_id"},
    }
    for event in events:
        assert set(event) == listed[event["event"]]
    logged = [str(value) for event in events for value in event.values()]
    for text in ai_text:
        if text.strip():
            assert not any(text.strip() in value for value in logged), f"AI text in log: {text!r}"


def test_made_up_test_id_is_logged_as_invalid_id(tmp_path):
    """NFR-10: a test ID that does not match ^[A-Za-z0-9._-]{1,32}$ is logged as "<invalid id>".
    The removed list in memory keeps the AI's text so the reviewer can see it; only the log changes.
    """
    made_up = "The lockout test with the 15 minute message"
    result, events = check(tmp_path, raw("invalid_test_id.json"))

    assert removed(result) == [(made_up, made_up, "unknown test ID"), ("U1", "", "ticket quote not found")]
    assert item_ids(result) == ["TC-02"]
    assert events == [
        {"event": "removed", "item_id": "<invalid id>", "test_id": "<invalid id>", "reason": "unknown test ID"},
        {"event": "duplicate", "test_id": "<invalid id>"},
        {"event": "candidate", "test_id": "TC-02", "group": "likely", "action": "update"},
        {"event": "removed", "item_id": "U1", "test_id": "", "reason": "ticket quote not found"},  # "" stays ""
    ]


@pytest.mark.parametrize(
    ("test_id", "logged"),
    [
        ("TC-01", "TC-01"),
        ("login_test.v2", "login_test.v2"),
        ("A" * 32, "A" * 32),
        ("", ""),  # no ID (a removed uncovered item)
        ("A" * 33, "<invalid id>"),  # too long
        ("TC 01", "<invalid id>"),  # space
        ("TC-01\n", "<invalid id>"),  # trailing newline: a plain "$" in the pattern would let this through
        ("TC-01; see the reason", "<invalid id>"),
        ("TC-０１", "<invalid id>"),  # fullwidth digits are not ASCII 0-9
    ],
    ids=["plain", "dot-underscore", "32-chars", "empty", "33-chars", "space", "newline", "free-text", "fullwidth"],
)
def test_every_logged_id_must_look_like_an_id(tmp_path, test_id, logged):
    """NFR-10: C7 applies the ID rule to every test_id and item_id it logs, in every event."""
    log = tmp_path / "t.log.jsonl"
    record = RunRecord("run-1", log)
    record.candidate(test_id=test_id, group="likely", action="update")
    record.removed(item_id=test_id, test_id=test_id, reason="unknown test ID")
    record.duplicate(test_id=test_id)
    record.decision(item_id=test_id, status="accepted", final_action="update")
    record.added(test_id=test_id)

    ids_logged = [value for event in read_events(log) for key, value in event.items() if key in ("test_id", "item_id")]
    assert ids_logged == [logged] * 6  # candidate 1, removed 2, duplicate 1, decision 1, added 1
