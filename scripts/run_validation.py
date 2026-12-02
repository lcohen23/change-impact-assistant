"""Stage 6 validation runs (SPEC Section 10, data/answer_key/SCORING.md rule 1): run impact-check on each
ticket in data/tickets/ against data/test_library.csv, in two rounds (run1, run2): 20 paid calls.

Each run answers accept at every review item and finish at the last prompt (quit at any other prompt),
so the export holds every item that passed the quote check. Each run writes, in
docs/evidence/stage6/<round>/: Txx.csv, Txx.log.jsonl and Txx_transcript.txt. The transcript ends with
the exit code and the wall time from process start until the first review prompt appeared (NFR-06: the
full review list within 60 s).

--s4 runs scenario S4 instead: T01 once with IMPACT_API_KEY set to a value that is not a key, saved to
docs/evidence/stage6/s4_invalid_key/ (expected: exit 2, no export).

    python scripts/run_validation.py                              # run1 and run2, T01 to T10: 20 paid calls
    python scripts/run_validation.py --rounds run1 --tickets T01  # only these runs
    python scripts/run_validation.py --s4                         # S4: the API refuses the key

Never reads data/answer_key/. Runs from the repo root with relative paths, so no personal folder names
reach the evidence. Needs IMPACT_API_KEY; the key is never printed. A run's earlier files are replaced.
"""

import argparse
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TICKETS = tuple(f"T{number:02d}" for number in range(1, 11))
ROUNDS = ("run1", "run2")
LIBRARY = "data/test_library.csv"
EVIDENCE = "docs/evidence/stage6"
S4_FOLDER = "s4_invalid_key"
S4_TICKET = "T01"
S4_KEY = "not-a-key-scenario-s4"  # S4: a value the API refuses
ANSWERS = {"Decision for ": "accept", "Add a test or finish ": "finish"}  # by how the prompt line starts
KILL_AFTER_S = 180  # a run still going after this is stopped (the AI request itself times out at 50 s)
COMMAND = [sys.executable, "-m", "impact_check.cli"]


def run_one(folder: str, ticket: str, env: dict[str, str]) -> dict:
    """Run impact-check on one ticket, answering each prompt as it appears. Writes the transcript and
    returns the exit code and the seconds until the first review prompt (None if none appeared)."""
    for name in (f"{ticket}.csv", f"{ticket}.log.jsonl", f"{ticket}_transcript.txt"):
        (ROOT / folder / name).unlink(missing_ok=True)  # a fresh run: no overwrite prompt, no old log lines
    command = [*COMMAND, "--ticket", f"data/tickets/{ticket}.txt", "--library", LIBRARY, "--out", f"{folder}/{ticket}.csv"]

    start = time.monotonic()
    child = subprocess.Popen(
        command, cwd=ROOT, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8",
    )  # fmt: skip  # the tool writes UTF-8; stderr is merged so the screen reads in order
    timer = threading.Timer(KILL_AFTER_S, child.kill)
    timer.start()
    screen, first_prompt_s = "", None
    while character := child.stdout.read(1):
        screen += character
        line = screen.rsplit("\n", 1)[-1]
        if line.endswith("]: "):  # every prompt ends this way, and input() waits after it
            if first_prompt_s is None:
                first_prompt_s = time.monotonic() - start  # NFR-06: the review list is on screen
            answer = next((answer for prefix, answer in ANSWERS.items() if line.startswith(prefix)), "quit")
            screen += answer + "\n"  # as a terminal echoes what is typed
            try:
                child.stdin.write(answer + "\n")
                child.stdin.flush()
            except OSError:
                break  # the child has gone (killed)
    code = child.wait()
    timer.cancel()

    waited = f"{first_prompt_s:.2f} s" if first_prompt_s is not None else "none (no review prompt appeared)"
    footer = f"\n--- exit code: {code}\n--- time to first review prompt: {waited}\n"
    (ROOT / folder / f"{ticket}_transcript.txt").write_text(screen + footer, encoding="utf-8")
    return {"exit_code": code, "first_prompt": waited}


def _ai_response(folder: str, ticket: str) -> str:
    """The ai_response status and duration_s from the run log, for the progress line."""
    log = ROOT / folder / f"{ticket}.log.jsonl"
    events = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
    ai = next((event for event in events if event["event"] == "ai_response"), None)
    return f"ai_response {ai['status']}, duration_s {ai['duration_s']}" if ai else "no ai_response"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Stage 6 validation runs.")
    parser.add_argument("--rounds", nargs="+", choices=ROUNDS, default=list(ROUNDS))
    parser.add_argument("--tickets", nargs="+", choices=TICKETS, default=list(TICKETS))
    parser.add_argument("--s4", action="store_true", help="scenario S4: T01 once with an invalid key")
    args = parser.parse_args(argv)

    env = dict(os.environ)
    if args.s4:
        env["IMPACT_API_KEY"] = S4_KEY
        jobs = [(f"{EVIDENCE}/{S4_FOLDER}", S4_TICKET)]
    else:
        if not env.get("IMPACT_API_KEY", "").strip():
            print("IMPACT_API_KEY is not set: nothing was sent.")
            return 1
        jobs = [(f"{EVIDENCE}/{name}", ticket) for name in args.rounds for ticket in args.tickets]

    for folder, ticket in jobs:
        (ROOT / folder).mkdir(parents=True, exist_ok=True)
        result = run_one(folder, ticket, env)
        print(
            f"{Path(folder).name} {ticket}: exit {result['exit_code']}, {_ai_response(folder, ticket)}, "
            f"first review prompt {result['first_prompt']}",
            flush=True,
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
