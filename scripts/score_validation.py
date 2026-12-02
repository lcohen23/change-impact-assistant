"""Stage 6 scoring (SPEC Section 10): score the validation runs against the answer key, following
data/answer_key/SCORING.md "How runs are scored". This is the only code in the repo that reads
data/answer_key/. Nothing is sent anywhere.

Reads the runs written by scripts/run_validation.py (docs/evidence/stage6/run1/ and run2/: Txx.log.jsonl,
Txx.csv, Txx_transcript.txt) and the S4 run (s4_invalid_key/), and writes docs/evidence/stage6/results.md
(tables) and results.json. Headline numbers are run1; run2 is shown for repeatability (R4). Scenario S1
(T01, run1) is judged from the ticket and the library only, not from the answer key. A "Scoring notes"
section explains how the matching rules were applied.

    python scripts/score_validation.py
"""

import csv
import json
import re
import statistics
import string
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KEY = ROOT / "data" / "answer_key"
TICKETS = ROOT / "data" / "tickets"
LIBRARY = ROOT / "data" / "test_library.csv"
EVIDENCE = ROOT / "docs" / "evidence" / "stage6"
ROUNDS = ("run1", "run2")
HEADLINE = "run1"  # SCORING.md rule 1
S4_FOLDER = "s4_invalid_key"
S4_TICKET = "T01"
S1_TICKET = "T01"  # S1, the normal ticket (design report section 2.2)
S1_REMEMBER_ME = "remember me"  # S1: the library test whose title names the removed checkbox
S1_CHOICE_WORDS = ("sms", "authenticator app")  # S1: ticket sentences naming both 2FA methods

SHARED_WORDS = 5  # SCORING.md rule 5: at least 5 consecutive words in common
REASON_WORD_LIMIT = 25  # NFR-05
TIME_TARGET_S = 60  # NFR-06
TARGETS = {"recall": 0.80, "precision": 0.60, "uncovered": 0.80}  # SCORING.md rule 6
STEP_QUOTE_SEPARATOR = " | "  # how the export joins step quotes (SPEC 8)
NO_AFFECTED_TESTS = "No affected tests found"  # SPEC 6 rule 8, scenario S3

# The footer scripts/run_validation.py writes at the end of each transcript.
EXIT_CODE_LINE = re.compile(r"^--- exit code: (-?\d+)$", re.MULTILINE)
FIRST_PROMPT_LINE = re.compile(r"^--- time to first review prompt: ([0-9.]+) s$", re.MULTILINE)

# SCORING.md rule 5 and SPEC 6 rule 1: curly and variant quotation marks count as straight ones.
_STRAIGHT_QUOTES = str.maketrans(
    dict.fromkeys("“”„‟″‶＂", '"')  # “ ” „ ‟ ″ ‶ ＂
    | dict.fromkeys("‘’‚‛′‵ʼ＇", "'")  # ‘ ’ ‚ ‛ ′ ‵ ʼ ＇
)


# --- matching -------------------------------------------------------------------------------------


def normalize(text: str) -> str:
    """SCORING.md rule 5: standardize quotation marks and collapse every run of whitespace."""
    return " ".join(text.translate(_STRAIGHT_QUOTES).split())


def _word_runs(text: str) -> set[tuple[str, ...]]:
    """Every run of SHARED_WORDS consecutive words. A word loses the punctuation around it, so
    "(2FA)" and "2FA" are the same word; marks inside a word ("two-factor", "9:00") stay."""
    words = [word for word in (word.strip(string.punctuation) for word in text.split()) if word]
    return {tuple(words[i : i + SHARED_WORDS]) for i in range(len(words) - SHARED_WORDS + 1)}


def uncovered_match(quote: str, sentence: str) -> str | None:
    """SCORING.md rule 5: how a tool's uncovered quote matches a key sentence, after normalizing both:
    "contains" (the quote holds the sentence), "contained" (the sentence holds the quote),
    "shared words" (5 or more consecutive words in common), or None. An empty quote matches nothing.
    """
    quote, sentence = normalize(quote), normalize(sentence)
    if not quote or not sentence:
        return None
    if sentence in quote:
        return "contains"
    if quote in sentence:
        return "contained"
    if _word_runs(quote) & _word_runs(sentence):
        return "shared words"
    return None


# --- reading the runs -----------------------------------------------------------------------------


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def load_run(folder: Path, ticket: str) -> dict:
    """One run's files. A file that is missing (a run that failed before export) reads as empty."""
    log = folder / f"{ticket}.log.jsonl"
    export = folder / f"{ticket}.csv"
    transcript = folder / f"{ticket}_transcript.txt"
    text = transcript.read_text(encoding="utf-8") if transcript.exists() else ""
    exit_code = EXIT_CODE_LINE.search(text)
    first_prompt = FIRST_PROMPT_LINE.search(text)
    return {
        "events": [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines() if line.strip()]
        if log.exists()
        else [],
        "rows": _read_csv(export) if export.exists() else [],
        "exported": export.exists(),
        "transcript": text,
        "exit_code": int(exit_code.group(1)) if exit_code else None,
        "first_prompt_s": float(first_prompt.group(1)) if first_prompt else None,
    }


def listed_tests(events: list[dict]) -> dict[str, dict[str, str]]:
    """SCORING.md rule 2: the tests in the main list after the quote check, with the group and action
    the AI gave, from the candidate events. C4 logs a candidate only for a test that passed the quote
    check, so removed items never count; a repeated test ID counts once (its first event).
    """
    listed: dict[str, dict[str, str]] = {}
    for event in events:
        if event["event"] == "candidate":
            listed.setdefault(event["test_id"], {"group": event["group"], "action": event["action"]})
    return listed


def _events(events: list[dict], name: str) -> list[dict]:
    return [event for event in events if event["event"] == name]


# --- scoring --------------------------------------------------------------------------------------


def ratio(count: int, total: int) -> float | None:
    """count / total, or None when there is nothing to divide by (for example recall for T03)."""
    return count / total if total else None


def score_tests(key_rows: list[dict], listed: dict[str, dict], tickets: list[str]) -> dict:
    """SCORING.md rules 2 to 4: found, missed and extra tests per ticket, then pooled counts.
    recall = found / key tests; precision = listed tests in the key / listed tests (the same count as
    found); group and action agreement are counted among found tests.
    """
    per_ticket = {}
    for ticket in tickets:
        key = {row["test_id"]: row for row in key_rows if row["ticket"] == ticket}
        mine = listed.get(ticket, {})
        found = sorted(set(key) & set(mine))
        per_ticket[ticket] = {
            "key": len(key),
            "listed": len(mine),
            "found": len(found),
            "found_ids": found,
            "missed_ids": sorted(set(key) - set(mine)),
            "extra_ids": sorted(set(mine) - set(key)),
            "group_match": sum(mine[test]["group"] == key[test]["group"] for test in found),
            "action_match": sum(mine[test]["action"] == key[test]["action"] for test in found),
        }
    pooled = {
        name: sum(scores[name] for scores in per_ticket.values())
        for name in ("key", "listed", "found", "group_match", "action_match")
    }
    for scores in [*per_ticket.values(), pooled]:
        scores["recall"] = ratio(scores["found"], scores["key"])
        scores["precision"] = ratio(scores["found"], scores["listed"])
        scores["group_agreement"] = ratio(scores["group_match"], scores["found"])
        scores["action_agreement"] = ratio(scores["action_match"], scores["found"])
    return {"per_ticket": per_ticket, "pooled": pooled}


def score_uncovered(key_items: list[dict], quotes: dict[str, list[str]]) -> dict:
    """SCORING.md rule 5: a key item is found if any uncovered quote exported for its ticket matches it.
    Pooled over every key item, and without the hidden items (in_ticket_text = no). Also lists the
    tool's quotes that match no key item.
    """
    items = []
    for item in key_items:
        match = next(
            ((how, quote) for quote in quotes.get(item["ticket"], []) if (how := uncovered_match(quote, item["sentence"]))),
            (None, None),
        )
        items.append(
            {
                "item_id": item["item_id"],
                "ticket": item["ticket"],
                "hidden": item["in_ticket_text"] == "no",
                "match": match[0],
                "quote": match[1],
            }
        )
    unmatched = [
        {"ticket": ticket, "quote": quote}
        for ticket, ticket_quotes in quotes.items()
        for quote in ticket_quotes
        if not any(uncovered_match(quote, item["sentence"]) for item in key_items if item["ticket"] == ticket)
    ]
    visible = [item for item in items if not item["hidden"]]
    found = sum(item["match"] is not None for item in items)
    found_visible = sum(item["match"] is not None for item in visible)
    return {
        "items": items,
        "found": found,
        "total": len(items),
        "rate": ratio(found, len(items)),
        "found_visible": found_visible,
        "visible": len(visible),
        "rate_visible": ratio(found_visible, len(visible)),
        "tool_items": sum(len(ticket_quotes) for ticket_quotes in quotes.values()),
        "unmatched_tool_items": unmatched,
    }


def recheck_quotes(rows: list[dict], ticket_text: str, steps: dict[str, str]) -> dict:
    """NFR-03: check every exported quote again against the source files. A ticket quote must appear in
    the ticket; each step quote must fit inside one step (one line of the steps cell) of that row's test.
    Added rows carry no quotes.
    """
    ticket = normalize(ticket_text)
    checked, failures = 0, []
    for row in rows:
        if row["type"] == "added":
            continue
        quotes = [("ticket", row["ticket_quote"], [ticket])]
        if row["type"] == "test":
            lines = [normalize(line) for line in steps.get(row["test_id"], "").splitlines()]
            quotes += [("step", quote, lines) for quote in row["step_quotes"].split(STEP_QUOTE_SEPARATOR)]
        for kind, quote, sources in quotes:
            checked += 1
            if not normalize(quote) or not any(normalize(quote) in source for source in sources):
                failures.append({"type": row["type"], "test_id": row["test_id"], "kind": kind, "quote": quote})
    return {"checked": checked, "passed": checked - len(failures), "failures": failures}


def reason_lengths(rows: list[dict]) -> list[dict]:
    """NFR-05: the word count of each exported reason (test rows only)."""
    return [{"test_id": row["test_id"], "words": len(row["reason"].split())} for row in rows if row["type"] == "test"]


def _spread(values: list[float]) -> dict:
    return {"max": max(values), "median": statistics.median(values)} if values else {"max": None, "median": None}


def score_round(folder: Path, tickets: list[str], texts: dict, steps: dict, key: tuple[list, list]) -> dict:
    """Every Stage 6 measure for one round (run1 or run2)."""
    affected, uncovered = key
    runs, quotes, rechecks, reasons = {}, {}, [], []
    for ticket in tickets:
        run = load_run(folder, ticket)
        ai = _events(run["events"], "ai_response")
        quotes[ticket] = [row["ticket_quote"] for row in run["rows"] if row["type"] == "uncovered"]
        recheck = recheck_quotes(run["rows"], texts[ticket], steps)
        rechecks.append(recheck)
        reasons += [{"ticket": ticket, **reason} for reason in reason_lengths(run["rows"])]
        runs[ticket] = {
            "exit_code": run["exit_code"],
            "exported": run["exported"],
            "export_rows": len(run["rows"]),
            "ai_status": ai[0]["status"] if ai else None,
            "duration_s": ai[0]["duration_s"] if ai else None,
            "first_prompt_s": run["first_prompt_s"],
            "listed": listed_tests(run["events"]),
            "removed": [{"item_id": e["item_id"], "test_id": e["test_id"], "reason": e["reason"]} for e in _events(run["events"], "removed")],
            "duplicates": [event["test_id"] for event in _events(run["events"], "duplicate")],
            "no_affected_tests_shown": NO_AFFECTED_TESTS in run["transcript"],
            "quote_failures": recheck["failures"],
        }
    over = [reason for reason in reasons if reason["words"] > REASON_WORD_LIMIT]
    checked = sum(recheck["checked"] for recheck in rechecks)
    passed = sum(recheck["passed"] for recheck in rechecks)
    durations = [run["duration_s"] for run in runs.values() if run["duration_s"] is not None]
    first_prompts = [run["first_prompt_s"] for run in runs.values() if run["first_prompt_s"] is not None]
    return {
        "runs": runs,
        "tests": score_tests(affected, {ticket: run["listed"] for ticket, run in runs.items()}, tickets),
        "uncovered": score_uncovered(uncovered, quotes),
        "quotes": {"checked": checked, "passed": passed, "rate": ratio(passed, checked)},
        "reasons": {
            "count": len(reasons),
            "over_limit": len(over),
            "over_limit_items": over,
            "max_words": max((reason["words"] for reason in reasons), default=None),
        },
        "timing": {"duration_s": _spread(durations), "first_prompt_s": _spread(first_prompts)},
    }


def repeatability(first: dict, second: dict, tickets: list[str]) -> dict:
    """R4: per ticket, the tests listed in each round and how many differ (listed in one round only);
    among tests listed in both, how many changed group or action."""
    result = {}
    for ticket in tickets:
        one, two = first["runs"][ticket]["listed"], second["runs"][ticket]["listed"]
        both = sorted(set(one) & set(two))
        result[ticket] = {
            "run1": sorted(one),
            "run2": sorted(two),
            "differ": len(set(one) ^ set(two)),
            "changed_group_or_action": [test for test in both if one[test] != two[test]],
        }
    return result


def score_s4(folder: Path) -> dict:
    """S4: the run with an invalid key. Expected: exit 2, ai_response error, run_ended failed, no export."""
    run = load_run(folder, S4_TICKET)
    ai = _events(run["events"], "ai_response")
    ended = _events(run["events"], "run_ended")
    return {
        "ran": bool(run["transcript"]),
        "exit_code": run["exit_code"],
        "exported": run["exported"],
        "ai_status": ai[0]["status"] if ai else None,
        "outcome": ended[0]["outcome"] if ended else None,
        "events": [event["event"] for event in run["events"]],
        "as_expected": run["exit_code"] == 2 and not run["exported"] and bool(ai) and ai[0]["status"] == "error",
    }


def ticket_sentences(text: str) -> list[str]:
    """The ticket's sentences, line by line, without a leading "- " bullet mark."""
    sentences = []
    for line in text.splitlines():
        sentences += [part for part in re.split(r"(?<=[.!?])\s+", line.strip().removeprefix("- ")) if part]
    return sentences


def score_s1(run: dict, quotes: list[str], ticket_text: str, library: list[dict]) -> dict:
    """S1 (normal ticket, T01), run1, from the ticket and the library only (never the answer key): the
    tests listed, with group and action; whether the "Remember me" test is listed with action retire;
    whether an exported uncovered quote matches (SCORING.md rule 5) a ticket sentence naming SMS and an
    authenticator app; the exit code and whether the export was written.
    """
    listed = run["listed"]
    remember_me = [
        {"test_id": row["id"].strip(), "title": row["title"].strip(), "listed": row["id"].strip() in listed,
         "action": listed.get(row["id"].strip(), {}).get("action")}
        for row in library
        if S1_REMEMBER_ME in row["title"].lower()
    ]  # fmt: skip
    choice = []
    for sentence in ticket_sentences(ticket_text):
        if all(word in sentence.lower() for word in S1_CHOICE_WORDS):
            how, quote = next(((how, q) for q in quotes if (how := uncovered_match(q, sentence))), (None, None))
            choice.append({"sentence": sentence, "match": how, "quote_words": len(quote.split()) if quote else None})
    return {
        "round": HEADLINE,
        "ticket": S1_TICKET,
        "exit_code": run["exit_code"],
        "exported": run["exported"],
        "listed": [
            {"test_id": test, **listed[test]} for test in sorted(listed, key=lambda test: (listed[test]["group"] != "likely", test))
        ],
        "remember_me": remember_me,
        "remember_me_retire": any(test["listed"] and test["action"] == "retire" for test in remember_me),
        "choice_sentences": choice,
        "choice_uncovered": any(sentence["match"] for sentence in choice),
    }


def scoring_notes(rounds: dict, key_uncovered: list[dict], quotes: dict[str, dict[str, list[str]]]) -> dict:
    """The facts behind the "Scoring notes" section. quotes holds each round's exported uncovered quotes
    by ticket. Items found only through the 5-word rule (each round); items found only through a quote
    contained in the key sentence, and run1 without them; quotes that match several key items (run1);
    time outside the AI request (first review prompt minus duration_s, every run)."""

    def matches(name: str, item: dict) -> list[tuple[str, str]]:
        found = (uncovered_match(quote, item["sentence"]) for quote in quotes[name].get(item["ticket"], []))
        return [(how, quote) for how, quote in zip(found, quotes[name].get(item["ticket"], [])) if how]

    shared_only = {
        name: [item["item_id"] for item in key_uncovered if (m := matches(name, item)) and all(how == "shared words" for how, _ in m)]
        for name in ROUNDS
    }
    contained_only = [
        {"item_id": item["item_id"], "hidden": item["in_ticket_text"] == "no", "quotes": [quote for _, quote in m]}
        for item in key_uncovered
        if (m := matches(HEADLINE, item)) and all(how == "contained" for how, _ in m)
    ]
    headline = rounds[HEADLINE]["uncovered"]
    multi = []
    for ticket, ticket_quotes in quotes[HEADLINE].items():
        for quote in ticket_quotes:
            items = [item["item_id"] for item in key_uncovered if item["ticket"] == ticket and uncovered_match(quote, item["sentence"])]
            if len(items) > 1:
                multi.append({"ticket": ticket, "quote_words": len(quote.split()), "item_ids": items})
    outside = [
        run["first_prompt_s"] - run["duration_s"]
        for r in rounds.values()
        for run in r["runs"].values()
        if run["first_prompt_s"] is not None and run["duration_s"] is not None
    ]
    return {
        "shared_words_only": shared_only,
        "contained_only": contained_only,
        "headline_without_contained_only": {
            "found": headline["found"] - len(contained_only),
            "total": headline["total"],
            "found_visible": headline["found_visible"] - sum(not item["hidden"] for item in contained_only),
            "visible": headline["visible"],
        },
        "multi_item_quotes": multi,
        "time_outside_ai_s": {"min": round(min(outside), 2), "max": round(max(outside), 2)} if outside else None,
    }


def score(key_dir: Path, ticket_dir: Path, library: Path, evidence: Path) -> dict:
    """Score every round in evidence/ against the key in key_dir. Returns the results as a dict."""
    key = (_read_csv(key_dir / "affected_tests.csv"), _read_csv(key_dir / "uncovered_items.csv"))
    tickets = sorted(path.stem for path in ticket_dir.glob("T*.txt"))
    texts = {ticket: (ticket_dir / f"{ticket}.txt").read_text(encoding="utf-8-sig") for ticket in tickets}
    library_rows = _read_csv(library)
    steps = {row["id"].strip(): row["steps"] for row in library_rows}
    rounds = {name: score_round(evidence / name, tickets, texts, steps, key) for name in ROUNDS}
    quotes = {
        name: {
            ticket: [row["ticket_quote"] for row in load_run(evidence / name, ticket)["rows"] if row["type"] == "uncovered"]
            for ticket in tickets
        }
        for name in ROUNDS
    }
    results = {
        "headline": HEADLINE,
        "tickets": tickets,
        "rounds": rounds,
        "repeatability": repeatability(rounds["run1"], rounds["run2"], tickets),
        "s4": score_s4(evidence / S4_FOLDER),
    }
    if S1_TICKET in tickets:
        run = rounds[HEADLINE]["runs"][S1_TICKET]
        results["s1"] = score_s1(run, quotes[HEADLINE][S1_TICKET], texts[S1_TICKET], library_rows)
    results["scoring_notes"] = scoring_notes(rounds, key[1], quotes)
    return results


# --- writing the results --------------------------------------------------------------------------


def show(count: int, total: int) -> str:
    """A count with its percentage, or n/a when there is nothing to divide by."""
    return f"{count}/{total} ({100 * count / total:.0f}%)" if total else "n/a"


def _seconds(value: float | None) -> str:
    return "-" if value is None else f"{value:.2f}"


def _ids(ids: list[str]) -> str:
    return ", ".join(ids) or "-"


def _table(header: list[str], rows: list[list]) -> list[str]:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    return lines + ["| " + " | ".join(str(cell) for cell in row) + " |" for row in rows] + [""]


def render(results: dict) -> str:
    """results.md: the tables, run1 as the headline and run2 beside it."""
    rounds, tickets = results["rounds"], results["tickets"]
    one, two = rounds["run1"], rounds["run2"]
    md = [
        "# Stage 6 validation results",
        "",
        "Written by `scripts/score_validation.py` from the runs in `docs/evidence/stage6/` and the answer key in "
        "`data/answer_key/`, following `data/answer_key/SCORING.md` (\"How runs are scored\"). Every run accepted "
        "every item, so each export holds every item that passed the quote check. Headline numbers are run1; "
        "run2 shows repeatability (R4). Results are reported as they came out.",
        "",
        "## Summary",
        "",
    ]

    def summary_row(name: str, target: str, value) -> list:
        return [name, target, value(one), value(two)]

    def slowest(name: str):
        return lambda r: _seconds(r["timing"][name]["max"])

    md += _table(
        ["Measure", "Target", "run1 (headline)", "run2"],
        [
            summary_row("Recall (FR-03)", "≥ 80%", lambda r: show(r["tests"]["pooled"]["found"], r["tests"]["pooled"]["key"])),
            summary_row("Precision (FR-03)", "≥ 60%", lambda r: show(r["tests"]["pooled"]["found"], r["tests"]["pooled"]["listed"])),
            summary_row("Uncovered found, all key items (FR-06)", "≥ 80%", lambda r: show(r["uncovered"]["found"], r["uncovered"]["total"])),
            summary_row(
                "Uncovered found, without the hidden T02 items",
                "-",
                lambda r: show(r["uncovered"]["found_visible"], r["uncovered"]["visible"]),
            ),
            summary_row("Group agreement (found tests)", "no pass mark", lambda r: show(r["tests"]["pooled"]["group_match"], r["tests"]["pooled"]["found"])),
            summary_row("Action agreement (found tests)", "no pass mark", lambda r: show(r["tests"]["pooled"]["action_match"], r["tests"]["pooled"]["found"])),
            summary_row("Exported quotes that pass the recheck (NFR-03)", "100%", lambda r: show(r["quotes"]["passed"], r["quotes"]["checked"])),
            summary_row(
                f"Reasons over {REASON_WORD_LIMIT} words (NFR-05)",
                "0",
                lambda r: f"{r['reasons']['over_limit']} of {r['reasons']['count']} (longest {r['reasons']['max_words']})",
            ),
            summary_row("Slowest time to first review prompt, s (NFR-06)", f"≤ {TIME_TARGET_S}", slowest("first_prompt_s")),
            summary_row("Slowest AI response duration_s", "-", slowest("duration_s")),
            summary_row(
                f'T03 shows "{NO_AFFECTED_TESTS}" (S3)',
                "yes",
                lambda r: "-" if "T03" not in r["runs"] else "yes" if r["runs"]["T03"]["no_affected_tests_shown"] else "no",
            ),
            summary_row(
                "Runs that exported (exit 0)",
                f"{len(tickets)}",
                lambda r: sum(run["exit_code"] == 0 for run in r["runs"].values()),
            ),
        ],
    )

    for name in ROUNDS:
        tests = rounds[name]["tests"]
        md += [f"## Affected tests per ticket ({name})", ""]
        rows = []
        for ticket in tickets:
            t = tests["per_ticket"][ticket]
            rows.append(
                [
                    ticket, t["key"], t["listed"], _ids(t["found_ids"]), _ids(t["missed_ids"]), _ids(t["extra_ids"]),
                    show(t["found"], t["key"]), show(t["found"], t["listed"]),
                    show(t["group_match"], t["found"]), show(t["action_match"], t["found"]),
                ]
            )  # fmt: skip
        p = tests["pooled"]
        rows.append(
            [
                "**All**", p["key"], p["listed"], p["found"], p["key"] - p["found"], p["listed"] - p["found"],
                show(p["found"], p["key"]), show(p["found"], p["listed"]),
                show(p["group_match"], p["found"]), show(p["action_match"], p["found"]),
            ]
        )  # fmt: skip
        md += _table(
            ["Ticket", "Key tests", "Listed", "Found", "Missed", "Listed, not in key", "Recall", "Precision", "Group agrees", "Action agrees"],
            rows,
        )

    md += ["## Uncovered items (FR-06)", ""]
    md += [
        "A key item is found if an exported uncovered quote for its ticket contains it, is contained in it, or "
        f"shares at least {SHARED_WORDS} consecutive words with it (after normalizing). Hidden items "
        "(`in_ticket_text = no`) cannot be quoted.",
        "",
    ]
    md += _table(
        ["Item", "Hidden", "run1", "run2"],
        [
            [a["item_id"], "yes" if a["hidden"] else "", a["match"] or "**not found**", b["match"] or "**not found**"]
            for a, b in zip(one["uncovered"]["items"], two["uncovered"]["items"])
        ],
    )
    for name in ROUNDS:
        unmatched = rounds[name]["uncovered"]["unmatched_tool_items"]
        md += [
            f"{name}: {rounds[name]['uncovered']['tool_items']} uncovered items exported; "
            f"{len(unmatched)} match no key item" + (":" if unmatched else "."),
            "",
        ]
        md += [f"- {item['ticket']}: \"{item['quote']}\"" for item in unmatched]
        md += [""] if unmatched else []

    md += ["## Timing (NFR-06)", ""]
    md += [
        "`duration_s` is the AI request time from the run log. Time to first review prompt is wall time from "
        "process start until the first review prompt appeared, measured by `scripts/run_validation.py`.",
        "",
    ]
    rows = [
        [
            ticket,
            *[value for name in ROUNDS for value in (
                rounds[name]["runs"][ticket]["exit_code"],
                _seconds(rounds[name]["runs"][ticket]["duration_s"]),
                _seconds(rounds[name]["runs"][ticket]["first_prompt_s"]),
            )],
        ]
        for ticket in tickets
    ]  # fmt: skip
    for stat in ("max", "median"):
        rows.append(
            [
                f"**{stat.capitalize()}**",
                *[value for name in ROUNDS for value in (
                    "", _seconds(rounds[name]["timing"]["duration_s"][stat]), _seconds(rounds[name]["timing"]["first_prompt_s"][stat]),
                )],
            ]
        )  # fmt: skip
    md += _table(
        ["Ticket", "run1 exit", "run1 duration_s", "run1 first prompt s", "run2 exit", "run2 duration_s", "run2 first prompt s"],
        rows,
    )

    md += ["## Repeatability (R4)", ""]
    md += _table(
        ["Ticket", "run1 tests", "run2 tests", "Differ", "Same test, other group or action"],
        [
            [ticket, _ids(r["run1"]), _ids(r["run2"]), r["differ"], _ids(r["changed_group_or_action"])]
            for ticket, r in results["repeatability"].items()
        ],
    )

    md += ["## Removed items and duplicates", ""]
    rows = []
    for name in ROUNDS:
        for ticket in tickets:
            run = rounds[name]["runs"][ticket]
            rows += [[name, ticket, item["item_id"], item["test_id"] or "-", item["reason"]] for item in run["removed"]]
            rows += [[name, ticket, test, test, "duplicate (first kept)"] for test in run["duplicates"]]
    md += _table(["Run", "Ticket", "Item", "Test", "Reason"], rows) if rows else ["None in either round.", ""]

    md += ["## Quote recheck (NFR-03) and reason length (NFR-05)", ""]
    for name in ROUNDS:
        r = rounds[name]
        failures = [f"{ticket} {f['test_id'] or f['type']} {f['kind']} quote" for ticket, run in r["runs"].items() for f in run["quote_failures"]]
        over = [f"{item['ticket']} {item['test_id']} ({item['words']} words)" for item in r["reasons"]["over_limit_items"]]
        md += [
            f"- {name}: {r['quotes']['passed']} of {r['quotes']['checked']} exported quotes found again in the ticket "
            f"or in one step of their test. Failures: {', '.join(failures) or 'none'}.",
            f"- {name}: {r['reasons']['over_limit']} of {r['reasons']['count']} reasons over {REASON_WORD_LIMIT} words"
            + (f": {', '.join(over)}." if over else "."),
        ]
    md += [""]

    md += ["## Scenarios", ""]
    if "s1" in results:
        md += _render_s1(results["s1"])
    if "T02" in tickets:
        t02 = one["tests"]["per_ticket"]["T02"]
        hidden = sum(item["hidden"] for item in one["uncovered"]["items"] if item["ticket"] == "T02")
        md.append(
            f"- **S2 (vague ticket, T02):** run1 found {t02['found']} of the {t02['key']} key tests "
            f"({_ids(sorted(t02['found_ids'] + t02['missed_ids']))}): {_ids(t02['found_ids'])}. The {hidden} hidden "
            "uncovered items cannot be quoted, so they count as not found."
        )
    if "T03" in tickets:
        shown = ["yes" if rounds[name]["runs"]["T03"]["no_affected_tests_shown"] else "no" for name in ROUNDS]
        listed = [_ids(sorted(rounds[name]["runs"]["T03"]["listed"])) for name in ROUNDS]
        md.append(
            f'- **S3 (no affected tests, T03):** "{NO_AFFECTED_TESTS}" shown: run1 {shown[0]}, run2 {shown[1]}. '
            f"Tests listed: run1 {listed[0]}, run2 {listed[1]}."
        )
    s4 = results["s4"]
    if s4["ran"]:
        md.append(
            f"- **S4 (invalid key, {S4_TICKET}):** exit code {s4['exit_code']}, ai_response {s4['ai_status']}, "
            f"run_ended {s4['outcome']}, export written: {'yes' if s4['exported'] else 'no'}. "
            + ("As expected." if s4["as_expected"] else "**Not as expected.**")
        )
    else:
        md.append(f"- **S4 (invalid key, {S4_TICKET}):** not run yet.")
    md.append("")
    md += _render_notes(results["scoring_notes"])
    return "\n".join(md)


def _yes(value: bool) -> str:
    return "yes" if value else "no"


def _render_s1(s1: dict) -> list[str]:
    """The S1 bullet: run1 only, from the ticket and library."""
    lines = [
        f"- **S1 (normal ticket, {s1['ticket']}), {s1['round']}:** exit code {s1['exit_code']}, "
        f"export written: {_yes(s1['exported'])}.",
        "  - Tests listed: " + (", ".join(f"{t['test_id']} ({t['group']}, {t['action']})" for t in s1["listed"]) or "none") + ".",
    ]
    if not s1["remember_me"]:
        lines.append('  - "Remember me" test: no library test has "Remember me" in its title.')
    for test in s1["remember_me"]:
        how = f"listed with action {test['action']}" if test["listed"] else "not listed"
        lines.append(
            f'  - "Remember me" test {test["test_id"]} ({test["title"]}) listed with action retire: '
            f"{_yes(test['listed'] and test['action'] == 'retire')} ({how})."
        )
    if not s1["choice_sentences"]:
        lines.append("  - SMS or authenticator app choice listed as uncovered: the ticket has no sentence naming both.")
    else:
        checked = "; ".join(
            f'"{c["sentence"]}": '
            + (f"matched ({c['match']}, by a {c['quote_words']}-word quote)" if c["match"] else "no exported uncovered quote matches")
            for c in s1["choice_sentences"]
        )
        count = len(s1["choice_sentences"])
        lines.append(
            f"  - SMS or authenticator app choice listed as uncovered: {_yes(s1['choice_uncovered'])}. "
            f"The ticket has {count} sentence{'s' if count != 1 else ''} naming SMS and an authenticator app, "
            f"checked by the SCORING.md rule 5 match: {checked}."
        )
    lines.append(
        "  - Validation runs accept every item by script, so the human review part of S1 is shown in the demo, not here."
    )
    return lines


def _render_notes(notes: dict) -> list[str]:
    """The "Scoring notes" section."""
    shared = [f"{name}: {_ids(items)}" for name, items in notes["shared_words_only"].items() if items]
    md = ["## Scoring notes", ""]
    md.append(
        f"- **{SHARED_WORDS} consecutive words (SCORING.md rule 5):** both texts are normalized and split into words at "
        'spaces. Punctuation around a word is ignored, so "(2FA)" and "2FA" are the same word, and letter case is kept. '
        f"A match needs the same {SHARED_WORDS} words in the same order in both texts. "
        + (
            f"Items found only by this rule: {'; '.join(shared)}."
            if shared
            else 'No key item in either round was found by this rule alone; every match was "contains" or "contained".'
        )
    )
    without = notes["headline_without_contained_only"]
    if notes["contained_only"]:
        examples = "; ".join(
            f"{item['item_id']}, through " + " and ".join(f'"{quote}" ({len(quote.split())} words)' for quote in item["quotes"])
            for item in notes["contained_only"]
        )
        md.append(
            "- **Short quotes count:** a quote contained in a key sentence counts, whatever its length. In "
            f"{HEADLINE}, found only this way: {examples}. Without "
            f"{'it' if len(notes['contained_only']) == 1 else 'them'}, {HEADLINE} uncovered found would be "
            f"{show(without['found'], without['total'])}, or {show(without['found_visible'], without['visible'])} "
            "without the hidden T02 items."
        )
    else:
        md.append(f"- **Short quotes count:** a quote contained in a key sentence counts, whatever its length. No {HEADLINE} item relied on it.")
    multi = "; ".join(
        f"{quote['ticket']}, one {quote['quote_words']}-word quote: {_ids(quote['item_ids'])}" for quote in notes["multi_item_quotes"]
    )
    md.append(
        "- **One quote can match several key items:** a quote that contains several key sentences finds each of them. "
        + (f"In {HEADLINE}: {multi}." if multi else f"No {HEADLINE} quote did.")
    )
    outside = notes["time_outside_ai_s"]
    md.append(
        "- **NFR-06 times include start-up:** time to first review prompt is measured from process start, so it includes "
        "about 4 s of Python and SDK start-up before the AI request"
        + (
            f"; in these runs, the time outside the AI request (first prompt minus duration_s) was "
            f"{outside['min']:.2f} to {outside['max']:.2f} s."
            if outside
            else "."
        )
    )
    md.append(
        '- **S4 transcript order:** the S4 transcript shows the error line before "Loaded T01.txt" because the tool\'s '
        "output was read through a pipe, where the error (stderr) is written at once and the stdout line waits in a "
        "buffer until the process exits; a terminal shows the normal order."
    )
    md.append("")
    return md


def main() -> int:
    results = score(KEY, TICKETS, LIBRARY, EVIDENCE)
    (EVIDENCE / "results.json").write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (EVIDENCE / "results.md").write_text(render(results), encoding="utf-8")
    print(f"Wrote {EVIDENCE.relative_to(ROOT).as_posix()}/results.md and results.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
