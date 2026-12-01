"""C4: schema check and evidence check of the AI response (SPEC Sections 5 and 6).

check_evidence() turns the raw response text into ReviewItems in review order and
RemovedItems. It is the only place ReviewItems are created. It makes no network
calls and writes no files: its log events go through the RunRecord (C7).
"""

import json
from dataclasses import dataclass

from impact_check.models import (
    ACTIONS,
    GROUPS,
    Candidate,
    RemovedItem,
    ReviewItem,
    TestCase,
    Ticket,
    UncoveredItem,
)
from impact_check.run_record import RunRecord

NO_AFFECTED_TESTS = "No affected tests found"
NO_AUTOMATION = "none"  # FR-05: a blank automation_file is shown and exported as "none"

# Removal reasons (SPEC Section 3, RemovedItem).
UNKNOWN_TEST_ID = "unknown test ID"
TICKET_QUOTE_NOT_FOUND = "ticket quote not found"
STEP_QUOTE_NOT_FOUND = "step quote not found"


class SchemaError(Exception):
    """I2: the AI response does not match the SPEC Section 5 schema. The message names the problem."""


@dataclass
class EvidenceResult:
    """What C4 hands to review.

    items: test items (likely, then possibly), then uncovered items, all with status "suggested".
    removed: the removed list, in response order.
    message: NO_AFFECTED_TESTS if no test item survived, otherwise "".
    """

    items: list[ReviewItem]
    removed: list[RemovedItem]
    message: str


# --- Schema check (SPEC Section 5) ---------------------------------------------------

_RESPONSE_KEYS = {"affected_tests", "uncovered"}
_TEST_KEYS = {"test_id", "group", "action", "reason", "ticket_quote", "step_quotes"}
_UNCOVERED_KEYS = {"ticket_quote"}


def _require_object(value: object, keys: set[str], where: str) -> None:
    """I2: value must be a JSON object with exactly these keys, no more and no fewer."""
    if not isinstance(value, dict):
        raise SchemaError(f"{where} must be an object")
    missing = keys - value.keys()
    extra = value.keys() - keys
    if missing:
        raise SchemaError(f"{where} is missing key: {', '.join(sorted(missing))}")
    if extra:
        raise SchemaError(f"{where} has unexpected key: {', '.join(sorted(extra))}")


def _require_string(value: object, where: str) -> None:
    """I2: value must be a JSON string."""
    if not isinstance(value, str):
        raise SchemaError(f"{where} must be a string")


def _require_list(value: object, where: str) -> None:
    """I2: value must be a JSON list."""
    if not isinstance(value, list):
        raise SchemaError(f"{where} must be a list")


def parse_response(raw: str) -> tuple[list[Candidate], list[UncoveredItem]]:
    """I2: check the raw response against the SPEC Section 5 schema. Anything else raises SchemaError.

    Uncovered items are numbered U1, U2, ... in response order.
    """
    try:
        data = json.loads(raw)
    except ValueError:  # json.JSONDecodeError is a ValueError
        raise SchemaError("response is not valid JSON") from None
    _require_object(data, _RESPONSE_KEYS, "response")
    _require_list(data["affected_tests"], "affected_tests")
    _require_list(data["uncovered"], "uncovered")

    candidates: list[Candidate] = []
    for number, entry in enumerate(data["affected_tests"], start=1):
        where = f"affected_tests item {number}"
        _require_object(entry, _TEST_KEYS, where)
        for key in ("test_id", "reason", "ticket_quote"):
            _require_string(entry[key], f"{where} {key}")
        if entry["group"] not in GROUPS:
            raise SchemaError(f"{where} group must be likely or possibly")
        if entry["action"] not in ACTIONS:
            raise SchemaError(f"{where} action must be update or retire")
        quotes = entry["step_quotes"]
        if not isinstance(quotes, list) or not quotes or not all(isinstance(q, str) for q in quotes):
            raise SchemaError(f"{where} step_quotes must be a non-empty list of strings")
        candidates.append(
            Candidate(
                test_id=entry["test_id"],
                group=entry["group"],
                action=entry["action"],
                reason=entry["reason"],
                ticket_quote=entry["ticket_quote"],
                step_quotes=list(quotes),
            )
        )

    uncovered: list[UncoveredItem] = []
    for number, entry in enumerate(data["uncovered"], start=1):
        where = f"uncovered item {number}"
        _require_object(entry, _UNCOVERED_KEYS, where)
        _require_string(entry["ticket_quote"], f"{where} ticket_quote")
        uncovered.append(UncoveredItem(item_id=f"U{number}", ticket_quote=entry["ticket_quote"]))
    return candidates, uncovered


# --- Quote check (SPEC Section 6, NFR-03) ------------------------------------------------

# SPEC 6 rule 1: curly and variant quote marks are read as straight ones.
_STRAIGHT_QUOTES = str.maketrans(
    {
        "“": '"',  # “ left double quotation mark
        "”": '"',  # ” right double quotation mark
        "„": '"',  # „ double low-9 quotation mark
        "‟": '"',  # ‟ double high-reversed-9 quotation mark
        "″": '"',  # ″ double prime
        "‶": '"',  # ‶ reversed double prime
        "＂": '"',  # ＂ fullwidth quotation mark
        "‘": "'",  # ‘ left single quotation mark
        "’": "'",  # ’ right single quotation mark (the usual curly apostrophe)
        "‚": "'",  # ‚ single low-9 quotation mark
        "‛": "'",  # ‛ single high-reversed-9 quotation mark
        "′": "'",  # ′ prime
        "‵": "'",  # ‵ reversed prime
        "ʼ": "'",  # ʼ modifier letter apostrophe
        "＇": "'",  # ＇ fullwidth apostrophe
    }
)


def normalize(text: str) -> str:
    """NFR-03 (SPEC 6 rule 1): straighten quote marks, collapse each run of whitespace
    (spaces, tabs, line breaks) to one space, and strip the ends. Nothing else changes:
    matching stays exact and case-sensitive.
    """
    return " ".join(text.translate(_STRAIGHT_QUOTES).split())


def _found(quote: str, sources: list[str]) -> bool:
    """NFR-03: True if the quote, normalized, is not empty and appears inside one of the
    already-normalized sources.
    """
    quote = normalize(quote)
    return quote != "" and any(quote in source for source in sources)  # SPEC 6 rule 2: empty = not found


def _removal_reason(candidate: Candidate, ticket_text: str, library: dict[str, TestCase]) -> str | None:
    """NFR-03 (SPEC 6 rules 2 and 3): return why the item must be removed, or None if every check passes.

    Checks run in this order and the first failure is the reason: test ID, ticket quote, step quotes.
    Each step quote must sit inside ONE step of that same test (a step is one line of the steps
    cell), so a quote that runs across two numbered steps is not found.
    """
    test = library.get(candidate.test_id)
    if test is None:
        return UNKNOWN_TEST_ID
    if not _found(candidate.ticket_quote, [ticket_text]):
        return TICKET_QUOTE_NOT_FOUND
    steps = [normalize(step) for step in test.steps.splitlines()]
    for quote in candidate.step_quotes:
        if not _found(quote, steps):
            return STEP_QUOTE_NOT_FOUND  # one unsupported quote removes the whole item (rule 3)
    return None


def _test_item(candidate: Candidate, test: TestCase) -> ReviewItem:
    """FR-05: build a test ReviewItem. title and automation_file come from the library, never from the AI."""
    return ReviewItem(
        item_id=candidate.test_id,  # test items use their test ID as item_id
        kind="test",
        test_id=candidate.test_id,
        group=candidate.group,
        action=candidate.action,
        reason=candidate.reason,
        ticket_quote=candidate.ticket_quote,
        step_quotes=list(candidate.step_quotes),
        title=test.title,
        automation_file=test.automation_file or NO_AUTOMATION,  # FR-05: blank becomes "none"
        verified_step_count=len({normalize(quote) for quote in candidate.step_quotes}),  # rule 6: distinct quotes
        status="suggested",
    )


def added_item(test: TestCase, action: str) -> ReviewItem:
    """FR-05, SPEC 7: build the ReviewItem for a test the reviewer added. C5 calls this, so C4 stays the
    only place ReviewItems are created. title and automation_file come from the library. There is no AI
    group, action, reason or quote. An added test starts as "added by reviewer" with the reviewer's action.
    """
    return ReviewItem(
        item_id=test.id,  # like a test item, an added item uses its test ID as item_id
        kind="added",
        test_id=test.id,
        title=test.title,
        automation_file=test.automation_file or NO_AUTOMATION,  # FR-05: blank becomes "none"
        status="added by reviewer",
        final_action=action,
    )


def check_evidence(raw: str, ticket: Ticket, tests: list[TestCase], record: RunRecord) -> EvidenceResult:
    """C4, NFR-03: schema check, then quote check, duplicates and ordering (SPEC Sections 5 and 6).

    A SchemaError is raised before anything is logged, so a bad response gives no partial results.
    """
    candidates, uncovered = parse_response(raw)
    return check_quotes(candidates, uncovered, ticket, tests, record)


def check_quotes(
    candidates: list[Candidate],
    uncovered: list[UncoveredItem],
    ticket: Ticket,
    tests: list[TestCase],
    record: RunRecord,
) -> EvidenceResult:
    """C4, NFR-03: quote check, duplicates and ordering (SPEC Section 6) for a response that passed
    the schema check. Logs a candidate event per kept test, a removed event per removed item, and a
    duplicate event per repeated test ID.
    """
    library = {test.id: test for test in tests}
    ticket_text = normalize(ticket.text)

    kept: list[ReviewItem] = []
    removed: list[RemovedItem] = []
    seen_ids: set[str] = set()
    for candidate in candidates:
        if candidate.test_id in seen_ids:
            # SPEC 6 rule 5: keep the first item for a test ID (in response order) and log the repeat.
            record.duplicate(test_id=candidate.test_id)
            continue
        seen_ids.add(candidate.test_id)
        reason = _removal_reason(candidate, ticket_text, library)
        if reason is not None:
            # SPEC 6 rule 3: the whole item goes to the removed list; partly supported items are never kept.
            removed.append(RemovedItem(item_id=candidate.test_id, test_id=candidate.test_id, reason=reason))
            record.removed(item_id=candidate.test_id, test_id=candidate.test_id, reason=reason)
            continue
        kept.append(_test_item(candidate, library[candidate.test_id]))
        record.candidate(test_id=candidate.test_id, group=candidate.group, action=candidate.action)

    uncovered_items: list[ReviewItem] = []
    for item in uncovered:
        if _found(item.ticket_quote, [ticket_text]):  # SPEC 6 rule 4
            uncovered_items.append(ReviewItem(item_id=item.item_id, kind="uncovered", ticket_quote=item.ticket_quote))
        else:
            removed.append(RemovedItem(item_id=item.item_id, test_id="", reason=TICKET_QUOTE_NOT_FOUND))
            record.removed(item_id=item.item_id, test_id="", reason=TICKET_QUOTE_NOT_FOUND)

    # SPEC 6 rule 7: likely before possibly; within a group, most verified step quotes first,
    # then test ID ascending.
    test_items: list[ReviewItem] = []
    for group in GROUPS:
        in_group = [item for item in kept if item.group == group]
        test_items += sorted(in_group, key=lambda item: (-item.verified_step_count, item.test_id))

    message = "" if test_items else NO_AFFECTED_TESTS  # SPEC 6 rule 8
    return EvidenceResult(items=test_items + uncovered_items, removed=removed, message=message)
