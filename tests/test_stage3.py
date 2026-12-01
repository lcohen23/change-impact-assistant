"""Stage 3 tests: C2 (prompt_builder.py), C3 (ai_client.py) and their wiring in cli.py.

The Anthropic client is always the fake from conftest.py: no network calls, no real key.
"""

import json
import re
from importlib import resources
from pathlib import Path

import anthropic
import httpx2
import pytest
from conftest import FAKE_KEY

from impact_check import cli, config
from impact_check.ai_client import RESPONSE_SCHEMA
from impact_check.cli import load_library, load_ticket, main
from impact_check.prompt_builder import load_prompt
from impact_check.run_record import log_path_for

FIXTURES = (Path(__file__).parent / "fixtures").resolve()
DATA = (Path(__file__).parents[1] / "data").resolve()
VALID_TICKET = FIXTURES / "ticket_valid.txt"
VALID_LIBRARY = FIXTURES / "library_valid.csv"
VALID_REPLY = (FIXTURES / "ai_responses" / "valid.json").read_text(encoding="utf-8")
FENCED_REPLY = (FIXTURES / "ai_responses" / "not_json_fenced.txt").read_text(encoding="utf-8")
REQUEST = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")


def run(capsys, out, ticket=VALID_TICKET, library=VALID_LIBRARY):
    """Run the command once; return (exit code, stdout, stderr)."""
    code = main(["--ticket", str(ticket), "--library", str(library), "--out", str(out)])
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def read_log(out):
    return [json.loads(line) for line in log_path_for(out).read_text(encoding="utf-8").splitlines()]


def http_error(error_class, status, message):
    return error_class(message, response=httpx2.Response(status, request=REQUEST), body=None)


# --- Success path ------------------------------------------------------------------------


def test_success_path(capsys, tmp_path, fake_ai):
    """I2 (SPEC 5): C2, C3 and C4 run in order. ai_response (ok, duration_s) is logged before the
    candidates, a summary is printed, and the run stops at the Stage 4 placeholder with no export.
    """
    fake_ai.reply_text = VALID_REPLY
    out = tmp_path / "t01.csv"
    code, stdout, stderr = run(capsys, out)

    assert code == cli.EXIT_AI_ERROR  # temporary until Stage 4
    assert "Suggested: 1 likely, 1 possibly, 1 uncovered; 0 removed" in stdout
    assert "No affected tests found" not in stdout
    assert "Review is not built yet" in stderr
    log = read_log(out)
    assert [e["event"] for e in log] == ["run_started", "ai_response", "candidate", "candidate", "run_ended"]
    assert log[1]["status"] == "ok"
    assert isinstance(log[1]["duration_s"], float) and log[1]["duration_s"] >= 0
    assert log[-1]["outcome"] == "failed"
    assert len(fake_ai.requests) == 1  # one request per run
    assert [p.name for p in tmp_path.iterdir()] == ["t01.log.jsonl"]  # no export


def test_no_test_items_prints_no_affected_tests_found(capsys, tmp_path):
    """SPEC 6 rule 8: the summary says "No affected tests found" when no test item survives."""
    _, stdout, _ = run(capsys, tmp_path / "t.csv")  # the fake's default reply is empty

    assert "Suggested: 0 likely, 0 possibly, 0 uncovered; 0 removed" in stdout
    assert "No affected tests found" in stdout


# --- Failures ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("error", "status", "cause"),
    [
        (http_error(anthropic.InternalServerError, 500, "Internal server error"), "error", "HTTP 500"),
        (http_error(anthropic.RateLimitError, 429, "Rate limited"), "error", "HTTP 429"),
        (anthropic.APIConnectionError(request=REQUEST), "error", "could not reach the AI service"),
        (anthropic.APITimeoutError(request=REQUEST), "timeout", "no answer within 50 seconds"),
    ],
    ids=["http-500", "http-429", "connection", "timeout"],
)
def test_api_error_or_timeout_exits_2_logged_no_export(capsys, tmp_path, fake_ai, error, status, cause):
    """SPEC 5: an API error or timeout prints the cause, logs ai_response with its status and duration_s,
    ends the run as failed, exits 2, and gives no partial results and no export.
    """
    fake_ai.error = error
    out = tmp_path / "t.csv"
    code, stdout, stderr = run(capsys, out)

    assert code == cli.EXIT_AI_ERROR
    assert f"AI service {status}: " in stderr and cause in stderr
    log = read_log(out)
    assert [e["event"] for e in log] == ["run_started", "ai_response", "run_ended"]
    assert log[1]["status"] == status
    assert log[1]["duration_s"] >= 0
    assert log[2]["outcome"] == "failed"
    assert "Suggested" not in stdout  # no partial results
    assert len(fake_ai.requests) == 1  # sent once: no automatic retry
    assert [p.name for p in tmp_path.iterdir()] == ["t.log.jsonl"]  # no export


@pytest.mark.parametrize("stop_reason", ["max_tokens", "refusal"])
def test_cut_off_or_declined_answer_is_an_ai_error(capsys, tmp_path, fake_ai, stop_reason):
    """SPEC 5: an answer cut off at max_tokens, or declined, is reported by its cause: exit 2, status error."""
    fake_ai.stop_reason = stop_reason
    out = tmp_path / "t.csv"
    code, _, stderr = run(capsys, out)

    assert code == cli.EXIT_AI_ERROR
    assert f"stop_reason: {stop_reason}" in stderr
    log = read_log(out)
    assert [e["event"] for e in log] == ["run_started", "ai_response", "run_ended"]
    assert log[1]["status"] == "error"


@pytest.mark.parametrize("value", [None, "", "   "], ids=["unset", "empty", "blank"])
def test_missing_key_exits_1_logged_and_nothing_sent(capsys, tmp_path, fake_ai, monkeypatch, value):
    """NFR-02, SPEC 1: without IMPACT_API_KEY the run prints a message, logs input_error, exits 1,
    and never builds a client or sends a request.
    """
    if value is None:
        monkeypatch.delenv("IMPACT_API_KEY")
    else:
        monkeypatch.setenv("IMPACT_API_KEY", value)
    out = tmp_path / "t.csv"
    code, _, stderr = run(capsys, out)

    assert code == cli.EXIT_INPUT_ERROR
    assert "Credential error: IMPACT_API_KEY is not set" in stderr
    log = read_log(out)
    assert [e["event"] for e in log] == ["run_started", "input_error", "run_ended"]
    assert log[1]["reason"] == "IMPACT_API_KEY is not set"
    assert fake_ai.clients == [] and fake_ai.requests == []


@pytest.mark.parametrize(
    "reply",
    [FENCED_REPLY, '{"affected_tests": []}', "No tests are affected.", ""],
    ids=["code-fence", "missing-key", "prose", "empty"],
)
def test_schema_failure_exits_2_with_schema_error(capsys, tmp_path, fake_ai, reply):
    """SPEC 5: a reply that fails C4's schema check prints the problem, logs ai_response with
    status schema_error, exits 2, and logs no candidates (no partial results).
    """
    fake_ai.reply_text = reply
    out = tmp_path / "t.csv"
    code, stdout, stderr = run(capsys, out)

    assert code == cli.EXIT_AI_ERROR
    assert "Schema error: " in stderr
    log = read_log(out)
    assert [e["event"] for e in log] == ["run_started", "ai_response", "run_ended"]
    assert log[1]["status"] == "schema_error"
    assert "Suggested" not in stdout


# --- What is sent ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("ticket", "library"),
    [(VALID_TICKET, VALID_LIBRARY), (DATA / "tickets" / "T01.txt", DATA / "test_library.csv")],
    ids=["fixture-library", "real-library"],
)
def test_request_holds_only_allowed_fields(capsys, tmp_path, fake_ai, ticket, library):
    """SPEC 5, I2: the request holds only the prompt, the ticket text, and each test's ID, title
    and steps. No automation_file value appears anywhere in it. (The real library is only read
    to build the request; the fake client sends nothing.)
    """
    run(capsys, tmp_path / "t.csv", ticket, library)
    [request] = fake_ai.requests

    assert set(request) == {"model", "max_tokens", "output_config", "system", "messages"}
    assert request["model"] == config.MODEL
    assert request["system"] == load_prompt(config.PROMPT_VERSION)
    [message] = request["messages"]
    assert message["role"] == "user"

    # Take the ticket text and every test's id, title and steps out of the message: only tags remain.
    loaded_ticket, tests = load_ticket(ticket), load_library(library)
    leftover = message["content"].replace(loaded_ticket.text.strip(), "", 1)
    for test in tests:
        for value in (test.id, test.title, test.steps):
            assert value in leftover
            leftover = leftover.replace(value, "", 1)
    assert re.sub(r"</?(ticket|tests|test|id|title|steps)>", "", leftover).strip() == ""

    sent = json.dumps(request)
    automation_files = {test.automation_file for test in tests if test.automation_file}
    assert automation_files  # the library really has some
    for value in automation_files:
        assert value not in sent
    assert "automation" not in sent


def test_client_has_50_second_timeout_and_no_retry(capsys, tmp_path, fake_ai):
    """NFR-09, SPEC 5: the client gets the key from IMPACT_API_KEY, timeout=50 and max_retries=0."""
    run(capsys, tmp_path / "t.csv")

    assert fake_ai.clients == [{"api_key": FAKE_KEY, "timeout": 50, "max_retries": 0}]
    assert config.TIMEOUT_SECONDS == 50


def test_structured_output_schema_matches_spec_5(capsys, tmp_path, fake_ai):
    """I2 (SPEC 5): the request asks for the SPEC 5 schema as structured output, with
    additionalProperties false on every object and enums for group and action.
    """
    run(capsys, tmp_path / "t.csv")
    output_config = fake_ai.requests[0]["output_config"]

    assert output_config == {"effort": config.EFFORT, "format": {"type": "json_schema", "schema": RESPONSE_SCHEMA}}
    test_item = RESPONSE_SCHEMA["properties"]["affected_tests"]["items"]
    uncovered_item = RESPONSE_SCHEMA["properties"]["uncovered"]["items"]
    assert set(RESPONSE_SCHEMA["properties"]) == set(RESPONSE_SCHEMA["required"]) == {"affected_tests", "uncovered"}
    assert (
        set(test_item["properties"])
        == set(test_item["required"])
        == {"test_id", "group", "action", "reason", "ticket_quote", "step_quotes"}
    )
    assert set(uncovered_item["properties"]) == set(uncovered_item["required"]) == {"ticket_quote"}
    assert test_item["properties"]["group"]["enum"] == ["likely", "possibly"]
    assert test_item["properties"]["action"]["enum"] == ["update", "retire"]
    assert test_item["properties"]["step_quotes"]["minItems"] == 1
    for schema_object in (RESPONSE_SCHEMA, test_item, uncovered_item):
        assert schema_object["additionalProperties"] is False


def test_prompt_states_the_spec_5_rules():
    """SPEC 5: the versioned prompt defines both groups, states the login rule, limits reasons to
    25 words, and asks for word-for-word quotes, one step per step quote, and bare JSON.
    """
    packaged = resources.files("impact_check") / "prompts" / f"impact_prompt_{config.PROMPT_VERSION}.md"
    assert packaged.is_file()  # the prompt is package data inside impact_check
    prompt = load_prompt(config.PROMPT_VERSION)
    for phrase in (
        "likely: a step performs or checks the changed behavior",
        "possibly: a step depends on the changed behavior without performing it",
        'a generic "Log in as..." setup step does not count for login or password changes',
        "at most 25 words",
        "word for word",
        "one step only",
        "no code fence",
    ):
        assert phrase in prompt
    assert "automation" not in prompt


# --- NFR-02: the key ---------------------------------------------------------------------------


@pytest.mark.parametrize("case", ["success", "error-echoing-the-key", "timeout", "schema-error"])
def test_key_never_appears_in_log_or_output(capsys, tmp_path, fake_ai, case):
    """NFR-02: the key never appears on stdout, stderr or in the log, even when an error message holds it."""
    if case == "success":
        fake_ai.reply_text = VALID_REPLY
    elif case == "error-echoing-the-key":
        fake_ai.error = http_error(anthropic.AuthenticationError, 401, f"invalid x-api-key: {FAKE_KEY}")
    elif case == "timeout":
        fake_ai.error = anthropic.APITimeoutError(request=REQUEST)
    else:
        fake_ai.reply_text = "not json"
    out = tmp_path / "t.csv"
    _, stdout, stderr = run(capsys, out)
    log_text = log_path_for(out).read_text(encoding="utf-8")

    for text in (stdout, stderr, log_text):
        assert FAKE_KEY not in text
    if case == "error-echoing-the-key":
        assert "invalid x-api-key: [hidden]" in stderr  # the key was in the error text and was replaced
