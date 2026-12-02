"""Stage 6: the scoring script (scripts/score_validation.py), checked against a tiny hand-made answer
key and fake run logs and exports in tmp_path. Never reads data/answer_key/ and sends nothing.
"""

import csv
import importlib.util
import json
from pathlib import Path

import pytest

from impact_check.export import COLUMNS

_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "score_validation.py"
_spec = importlib.util.spec_from_file_location("score_validation", _SCRIPT)
sv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sv)

# --- a tiny world: three tickets, three tests, a key ------------------------------------------------

LIBRARY = [
    {"id": "TC-01", "title": "Log in", "steps": "1. Open the login page.\n2. Enter the password.", "automation_file": ""},
    {"id": "TC-02", "title": "Reset a password", "steps": '1. Click "Forgot password".\n2. Enter a new password.', "automation_file": ""},
    {"id": "TC-03", "title": "Create a task", "steps": '1. Click "New task".\n2. Verify the task is listed.', "automation_file": ""},
]  # fmt: skip
TICKETS = {
    "T01": 'Passwords must now have 12 characters.\nThe "Forgot password" link moves under the form.\n',
    "T02": "Minor cleanup on the settings page.\n",
    "T03": "Users can now download a team progress report from the Reports page.\n",
}
KEY_TESTS = [
    {"ticket": "T01", "test_id": "TC-01", "group": "likely", "action": "update"},
    {"ticket": "T01", "test_id": "TC-02", "group": "possibly", "action": "update"},
    {"ticket": "T02", "test_id": "TC-03", "group": "likely", "action": "retire"},
]  # T03 has no key tests, like the real T03
KEY_UNCOVERED = [
    {"ticket": "T01", "item_id": "T01-U1", "sentence": "Passwords must now have 12 characters.", "in_ticket_text": "yes"},
    {"ticket": "T01", "item_id": "T01-U2", "sentence": 'The "Forgot password" link moves under the form.', "in_ticket_text": "yes"},
    {"ticket": "T02", "item_id": "T02-U1", "sentence": "Notification preferences move to their own page.", "in_ticket_text": "no"},
    {"ticket": "T03", "item_id": "T03-U1", "sentence": TICKETS["T03"].strip(), "in_ticket_text": "yes"},
]  # fmt: skip


def write_csv(path: Path, rows: list[dict], fields) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def make_world(tmp_path: Path) -> dict:
    """Write the key, tickets and library; return the paths score() takes."""
    paths = {"key": tmp_path / "key", "tickets": tmp_path / "tickets", "library": tmp_path / "library.csv", "evidence": tmp_path / "ev"}
    paths["key"].mkdir()
    paths["tickets"].mkdir()
    write_csv(paths["key"] / "affected_tests.csv", KEY_TESTS, ["ticket", "test_id", "group", "action"])
    write_csv(paths["key"] / "uncovered_items.csv", KEY_UNCOVERED, ["ticket", "item_id", "sentence", "in_ticket_text"])
    for ticket, text in TICKETS.items():
        (paths["tickets"] / f"{ticket}.txt").write_text(text, encoding="utf-8")
    write_csv(paths["library"], LIBRARY, ["id", "title", "steps", "automation_file"])
    return paths


def candidate(test_id, group="likely", action="update"):
    return {"event": "candidate", "test_id": test_id, "group": group, "action": action}


def removed(item_id, test_id, reason):
    return {"event": "removed", "item_id": item_id, "test_id": test_id, "reason": reason}


def ai(duration_s=4.0):
    return {"event": "ai_response", "status": "ok", "duration_s": duration_s}


def export_row(test_id, ticket_quote, step_quotes, reason="The step checks the changed rule."):
    return {"run_id": "r", "type": "test", "test_id": test_id, "title": "", "status": "accepted", "action": "update",
            "automation_file": "none", "reason": reason, "ticket_quote": ticket_quote, "step_quotes": step_quotes}  # fmt: skip


def uncovered_row(quote):
    return dict.fromkeys(COLUMNS, "") | {"run_id": "r", "type": "uncovered", "status": "accepted", "ticket_quote": quote}


def write_run(evidence, name, ticket, events, rows, *, exit_code=0, first_prompt_s=3.5, screen="Loaded\n"):
    """One fake run: the log, the export (only for exit 0) and the transcript with run_validation's footer."""
    folder = evidence / name
    folder.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps({"time": "t", "run_id": "r", **event}) for event in events]
    (folder / f"{ticket}.log.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    if exit_code == 0:
        write_csv(folder / f"{ticket}.csv", rows, COLUMNS)
    footer = f"--- exit code: {exit_code}\n"
    footer += f"--- time to first review prompt: {first_prompt_s:.2f} s\n" if first_prompt_s is not None else ""
    (folder / f"{ticket}_transcript.txt").write_text(screen + "\n" + footer, encoding="utf-8")


# --- SCORING.md rules 2 to 4: found tests, recall, precision, agreement ---------------------------------


def test_recall_and_precision_math():
    """SCORING.md rule 3: recall = found / key tests and precision = listed tests in the key / listed tests,
    per ticket and pooled (counts summed). Rule 4: group and action agreement among found tests."""
    listed = {
        "T01": {"TC-01": {"group": "likely", "action": "update"}, "TC-03": {"group": "possibly", "action": "update"}},
        "T02": {"TC-03": {"group": "possibly", "action": "retire"}},
        "T03": {"TC-02": {"group": "possibly", "action": "update"}},
    }
    scores = sv.score_tests(KEY_TESTS, listed, ["T01", "T02", "T03"])
    t01, t02, pooled = scores["per_ticket"]["T01"], scores["per_ticket"]["T02"], scores["pooled"]

    assert (t01["key"], t01["listed"], t01["found"]) == (2, 2, 1)
    assert (t01["found_ids"], t01["missed_ids"], t01["extra_ids"]) == (["TC-01"], ["TC-02"], ["TC-03"])
    assert (t01["recall"], t01["precision"]) == (0.5, 0.5)
    assert (t02["recall"], t02["precision"], t02["group_match"], t02["action_match"]) == (1.0, 1.0, 0, 1)
    assert (pooled["key"], pooled["listed"], pooled["found"]) == (3, 4, 2)
    assert pooled["recall"] == pytest.approx(2 / 3)
    assert pooled["precision"] == 0.5
    assert (pooled["group_agreement"], pooled["action_agreement"]) == (0.5, 1.0)


def test_a_ticket_with_no_key_tests_counts_only_toward_precision():
    """SCORING.md rule 3: T03 has no key tests, so its recall is n/a, not 0 or 100%. A test listed for
    it lowers precision; with nothing listed, its precision is n/a too."""
    some = sv.score_tests(KEY_TESTS, {"T03": {"TC-02": {"group": "likely", "action": "update"}}}, ["T03"])
    none = sv.score_tests(KEY_TESTS, {}, ["T03"])

    assert (some["per_ticket"]["T03"]["recall"], some["per_ticket"]["T03"]["precision"]) == (None, 0.0)
    assert (some["pooled"]["recall"], some["pooled"]["precision"]) == (None, 0.0)
    assert (none["per_ticket"]["T03"]["recall"], none["per_ticket"]["T03"]["precision"]) == (None, None)
    assert sv.show(0, 0) == "n/a"
    assert sv.show(2, 3) == "2/3 (67%)"


def test_duplicates_count_once():
    """SCORING.md rule 2: a test ID listed twice is one listed test (the first, with its group and action)."""
    events = [ai(), candidate("TC-01", "likely"), {"event": "duplicate", "test_id": "TC-01"}, candidate("TC-01", "possibly")]
    listed = sv.listed_tests(events)
    scores = sv.score_tests(KEY_TESTS, {"T01": listed}, ["T01"])

    assert listed == {"TC-01": {"group": "likely", "action": "update"}}
    assert (scores["pooled"]["listed"], scores["pooled"]["found"], scores["pooled"]["precision"]) == (1, 1, 1.0)


def test_removed_items_do_not_count_as_found():
    """SCORING.md rule 2: an item in the removed list is not found, even when its test is in the key, and
    it is not a listed test either."""
    events = [ai(), removed("TC-02", "TC-02", "step quote not found"), candidate("TC-01")]
    scores = sv.score_tests(KEY_TESTS, {"T01": sv.listed_tests(events)}, ["T01"])["per_ticket"]["T01"]

    assert (scores["found_ids"], scores["missed_ids"], scores["listed"]) == (["TC-01"], ["TC-02"], 1)


# --- SCORING.md rule 5: uncovered items -----------------------------------------------------------------

SENTENCE = "Passwords must now have 12 characters."


@pytest.mark.parametrize(
    ("quote", "match"),
    [
        ("Passwords must now have 12 characters. The login page changes.", "contains"),
        ("have 12 characters", "contained"),
        ("All passwords must now have 12 characters or more", "shared words"),  # "must now have 12 characters"
        ("Users must now have 12 tokens", None),  # only 4 consecutive words in common
        ("Passwords  must\nnow have 12 characters.", "contains"),  # whitespace collapsed
        ("", None),  # an empty quote matches nothing
    ],
    ids=["contains", "contained", "five-shared-words", "four-shared-words", "whitespace", "empty"],
)
def test_uncovered_matching_rule(quote, match):
    """SCORING.md rule 5: after normalizing, the quote contains the key sentence, is contained in it, or
    shares at least 5 consecutive words with it. Fewer than 5 is not a match."""
    assert sv.uncovered_match(quote, SENTENCE) == match


def test_uncovered_matching_standardizes_quotes_and_ignores_punctuation_around_words():
    """SCORING.md rule 5: curly quotation marks count as straight ones; for the word rule, "(2FA)" is the
    word "2FA"."""
    assert sv.uncovered_match("The “Forgot password” link moves", 'The "Forgot password" link moves under the form.') == "contained"
    assert sv.uncovered_match("users must use (2FA) to log", "All users must use 2FA to log in.") == "shared words"


def test_uncovered_found_pooled_and_without_hidden_items():
    """SCORING.md rule 5: pooled over every key item, and again without the hidden ones. A quote from one
    ticket never matches another ticket's item; quotes that match no key item are listed."""
    quotes = {"T01": [SENTENCE, "Not a key item at all here"], "T03": [SENTENCE]}
    result = sv.score_uncovered(KEY_UNCOVERED, quotes)

    assert [(item["item_id"], item["match"]) for item in result["items"]] == [
        ("T01-U1", "contains"), ("T01-U2", None), ("T02-U1", None), ("T03-U1", None),
    ]  # fmt: skip
    assert (result["found"], result["total"], result["found_visible"], result["visible"]) == (1, 4, 1, 3)
    assert result["tool_items"] == 3
    assert result["unmatched_tool_items"] == [
        {"ticket": "T01", "quote": "Not a key item at all here"},
        {"ticket": "T03", "quote": SENTENCE},
    ]


# --- NFR-03 recheck, NFR-05 reasons ---------------------------------------------------------------------


def test_quote_recheck():
    """NFR-03: a ticket quote must be in the ticket (curly marks and spacing aside) and each step quote
    in one step of its test; a quote across two steps, or from another test, fails."""
    steps = {row["id"]: row["steps"] for row in LIBRARY}
    rows = [
        export_row("TC-02", "The “Forgot password” link   moves", 'Click "Forgot password". | Enter a new password.'),
        export_row("TC-01", "Passwords must now have 12 characters.", "Open the login page. 2. Enter the password."),
        export_row("TC-01", "Passwords must now have 13 characters.", 'Click "New task".'),
        uncovered_row("under the form."),
        dict.fromkeys(COLUMNS, "") | {"type": "added", "test_id": "TC-03"},  # added rows carry no quotes
    ]
    result = sv.recheck_quotes(rows, TICKETS["T01"], steps)

    assert (result["checked"], result["passed"]) == (8, 5)
    assert [(f["test_id"], f["kind"]) for f in result["failures"]] == [("TC-01", "step"), ("TC-01", "ticket"), ("TC-01", "step")]


def test_reason_word_counts():
    """NFR-05: each exported reason's word count; only test rows have reasons."""
    rows = [export_row("TC-01", "", "", reason="word " * 25), export_row("TC-02", "", "", reason="word " * 26), uncovered_row("q")]
    assert sv.reason_lengths(rows) == [{"test_id": "TC-01", "words": 25}, {"test_id": "TC-02", "words": 26}]


# --- S1 (normal ticket, T01), run1, from the ticket and library only -------------------------------------

CHOICE = "Users choose one of two methods: a code sent by SMS, or a code from an authenticator app."
SETUP = "A setup window walks the user through choosing SMS or an authenticator app."
S1_TICKET = (
    f"T01: Require 2FA\n\nAll users must use 2FA. {CHOICE}\n\n"
    f"- New accounts set up 2FA. {SETUP}\n"
    '- The "Remember me" checkbox has been removed.\n'
)
S1_LIBRARY = [*LIBRARY, {"id": "TC-04", "title": "Remember me keeps the user logged in", "steps": '1. Check "Remember me".', "automation_file": ""}]  # fmt: skip
LIKELY_UPDATE = {"group": "likely", "action": "update"}


def s1_run(listed, exit_code=0, exported=True):
    """The run1 T01 fields score_s1 reads (as score_round builds them)."""
    return {"listed": listed, "exit_code": exit_code, "exported": exported}


def test_s1_lists_tests_finds_remember_me_and_the_sms_choice():
    """S1: the tests listed (likely first, then by ID) with group and action; the library test titled
    "Remember me" listed with action retire; each ticket sentence naming SMS and an authenticator app,
    bullet or not, checked with the SCORING.md rule 5 match; the exit code and export."""
    listed = {"TC-08": {"group": "possibly", "action": "update"}, "TC-04": {"group": "likely", "action": "retire"}, "TC-01": LIKELY_UPDATE}
    s1 = sv.score_s1(s1_run(listed), ["users enter a 2FA code", CHOICE], S1_TICKET, S1_LIBRARY)

    assert [(t["test_id"], t["group"], t["action"]) for t in s1["listed"]] == [
        ("TC-01", "likely", "update"), ("TC-04", "likely", "retire"), ("TC-08", "possibly", "update"),
    ]  # fmt: skip
    assert s1["remember_me"] == [{"test_id": "TC-04", "title": "Remember me keeps the user logged in", "listed": True, "action": "retire"}]
    assert s1["remember_me_retire"] is True
    assert s1["choice_sentences"] == [
        {"sentence": CHOICE, "match": "contains", "quote_words": len(CHOICE.split())},
        {"sentence": SETUP, "match": None, "quote_words": None},
    ]
    assert s1["choice_uncovered"] is True
    assert (s1["round"], s1["ticket"], s1["exit_code"], s1["exported"]) == ("run1", "T01", 0, True)


@pytest.mark.parametrize("listed", [{"TC-04": LIKELY_UPDATE}, {}], ids=["listed-with-update", "not-listed"])
def test_s1_reports_what_is_missing(listed):
    """S1: the "Remember me" test listed with update, or not listed, is not a retire; quotes that match
    neither SMS sentence leave the choice not listed as uncovered; a failed run shows exit 2, no export."""
    s1 = sv.score_s1(s1_run(listed, exit_code=2, exported=False), ["users enter a 2FA code"], S1_TICKET, S1_LIBRARY)

    assert s1["remember_me_retire"] is False
    assert (s1["choice_uncovered"], [c["match"] for c in s1["choice_sentences"]]) == (False, [None, None])
    assert (s1["exit_code"], s1["exported"]) == (2, False)


def test_s1_uses_the_scoring_rule_to_match_the_sms_choice():
    """S1: the SMS check is the SCORING.md rule 5 match, not a plain substring test: part of the sentence
    counts (contained), and a line break inside the quote is whitespace like any other."""
    s1 = sv.score_s1(s1_run({}), ["a code sent by SMS,\nor a code from an authenticator app"], S1_TICKET, S1_LIBRARY)

    assert [c["match"] for c in s1["choice_sentences"]] == ["contained", None]


def test_s1_rendered_lines():
    """S1 is written as one bullet with sub-bullets, in the order the S1 expectation is stated, and ends
    with the note that the human review part is shown in the demo."""
    s1 = sv.score_s1(s1_run({"TC-04": LIKELY_UPDATE, "TC-01": LIKELY_UPDATE}), [SETUP], S1_TICKET, S1_LIBRARY)
    lines = sv._render_s1(s1)

    assert lines[0] == "- **S1 (normal ticket, T01), run1:** exit code 0, export written: yes."
    assert lines[1] == "  - Tests listed: TC-01 (likely, update), TC-04 (likely, update)."
    assert lines[2] == (
        '  - "Remember me" test TC-04 (Remember me keeps the user logged in) listed with action retire: '
        "no (listed with action update)."
    )
    assert lines[3].startswith("  - SMS or authenticator app choice listed as uncovered: yes. The ticket has 2 sentences")
    assert f'"{CHOICE}": no exported uncovered quote matches' in lines[3]
    assert f'"{SETUP}": matched (contains, by a {len(SETUP.split())}-word quote)' in lines[3]
    assert lines[4] == "  - Validation runs accept every item by script, so the human review part of S1 is shown in the demo, not here."
    assert len(lines) == 5


def test_s1_without_a_remember_me_test_or_an_sms_sentence():
    """S1: a library with no "Remember me" title and a ticket with no SMS sentence are said plainly."""
    lines = sv._render_s1(sv.score_s1(s1_run({}), [], "Passwords change.\n", LIBRARY))

    assert '  - "Remember me" test: no library test has "Remember me" in its title.' in lines
    assert "  - SMS or authenticator app choice listed as uncovered: the ticket has no sentence naming both." in lines


# --- the whole script on fake runs ----------------------------------------------------------------------


def test_score_and_render_on_fake_runs(tmp_path):
    """score() reads both rounds and the S4 run from disk; render() writes every table without error."""
    paths = make_world(tmp_path)
    ev = paths["evidence"]
    t01_rows = [
        export_row("TC-01", "Passwords must now have 12 characters.", "Open the login page. | Enter the password."),
        export_row("TC-03", "Passwords must now have 12 characters.", 'Click "New task".', reason="word " * 30),
        uncovered_row(SENTENCE),
    ]
    t02_row = export_row("TC-03", "Minor cleanup", 'Click "New task".')
    for name, extra in (("run1", [candidate("TC-03", "possibly")]), ("run2", [])):  # run2 lists one test fewer
        t01_events = [ai(5.0), candidate("TC-01"), *extra, removed("TC-02", "TC-02", "step quote not found")]
        write_run(ev, name, "T01", t01_events, t01_rows[: 1 + len(extra)] + [t01_rows[2]])
        write_run(ev, name, "T02", [ai(3.0), candidate("TC-03", "possibly", "retire")], [t02_row], first_prompt_s=9.0)
        t03_rows = [uncovered_row("download a team progress report")]
        write_run(ev, name, "T03", [ai(2.0)], t03_rows, screen="No affected tests found\n")
    s4_events = [{"event": "ai_response", "status": "error", "duration_s": 0.4}, {"event": "run_ended", "outcome": "failed"}]
    write_run(ev, "s4_invalid_key", "T01", s4_events, [], exit_code=2, first_prompt_s=None)

    results = sv.score(paths["key"], paths["tickets"], paths["library"], ev)
    one, two = results["rounds"]["run1"], results["rounds"]["run2"]

    assert (one["tests"]["pooled"]["found"], one["tests"]["pooled"]["key"], one["tests"]["pooled"]["listed"]) == (2, 3, 3)
    assert one["runs"]["T01"]["removed"] == [{"item_id": "TC-02", "test_id": "TC-02", "reason": "step quote not found"}]
    assert (one["uncovered"]["found"], one["uncovered"]["found_visible"]) == (2, 2)
    assert (one["quotes"]["checked"], one["quotes"]["passed"]) == (9, 9)
    assert (one["reasons"]["over_limit"], one["reasons"]["max_words"]) == (1, 30)
    assert one["timing"]["first_prompt_s"] == {"max": 9.0, "median": 3.5}
    assert one["runs"]["T03"]["no_affected_tests_shown"] is True
    assert results["repeatability"]["T01"]["differ"] == 1 and two["tests"]["pooled"]["listed"] == 2
    assert results["s4"] | {"events": None} == {
        "ran": True, "exit_code": 2, "exported": False, "ai_status": "error", "outcome": "failed", "events": None, "as_expected": True,
    }  # fmt: skip

    assert results["s1"]["listed"] == [
        {"test_id": "TC-01", "group": "likely", "action": "update"},
        {"test_id": "TC-03", "group": "possibly", "action": "update"},
    ]
    notes = results["scoring_notes"]
    assert notes["contained_only"] == [{"item_id": "T03-U1", "hidden": False, "quotes": ["download a team progress report"]}]
    assert notes["headline_without_contained_only"] == {"found": 1, "total": 4, "found_visible": 1, "visible": 3}
    assert notes["shared_words_only"] == {"run1": [], "run2": []} and notes["multi_item_quotes"] == []

    page = sv.render(results)
    assert "| Recall (FR-03) | ≥ 80% | 2/3 (67%) | 2/3 (67%) |" in page
    assert "| T03 | 0 | 0 | - | - | - | n/a | n/a | n/a | n/a |" in page
    assert "As expected." in page
    assert "- **S1 (normal ticket, T01), run1:** exit code 0, export written: yes." in page
    assert page.index("**S1 (") < page.index("**S2 (") < page.index("## Scoring notes")
    assert 'T03-U1, through "download a team progress report" (5 words)' in page
    assert "would be 1/4 (25%), or 1/3 (33%) without the hidden T02 items" in page
