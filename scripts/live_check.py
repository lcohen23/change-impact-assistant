"""Live check: one real call to the Claude API, then review and export. Not a pytest test (it costs
money and needs a key).

Runs impact-check on the small fixture ticket and library in tests/fixtures/ (never on data/), with
the export in a temporary folder. It answers the prompts as they appear: accept at every review
item, finish at the last review prompt, and quit at any other prompt. Then it prints the terminal,
the run log and the export, and reports the exit code, duration_s and the number of export rows.
Needs IMPACT_API_KEY in the environment; the key itself is never printed.

    python scripts/live_check.py
"""

import csv
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TICKET = ROOT / "tests" / "fixtures" / "ticket_valid.txt"
LIBRARY = ROOT / "tests" / "fixtures" / "library_valid.csv"
ANSWERS = {"Decision for ": "accept", "Add a test or finish ": "finish"}  # by how the prompt line starts


def main() -> int:
    if not os.environ.get("IMPACT_API_KEY", "").strip():
        print("IMPACT_API_KEY is not set: nothing was sent.")
        return 1

    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder) / "live_check.csv"
        command = [sys.executable, "-m", "impact_check.cli", "--ticket", str(TICKET), "--library", str(LIBRARY), "--out", str(out)]
        child = subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8"
        )  # the tool writes UTF-8; stderr is merged so the screen reads in order
        screen = ""
        while character := child.stdout.read(1):
            screen += character
            line = screen.rsplit("\n", 1)[-1]
            if line.endswith("]: "):  # every prompt ends this way, and input() waits after it
                answer = next((answer for start, answer in ANSWERS.items() if line.startswith(start)), "quit")
                screen += answer + "\n"
                child.stdin.write(answer + "\n")
                child.stdin.flush()
        code = child.wait()

        log = out.with_name("live_check.log.jsonl")
        events = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
        rows = []
        if out.exists():
            with out.open(encoding="utf-8-sig", newline="") as file:
                rows = list(csv.DictReader(file))
            export_text = out.read_text(encoding="utf-8-sig")
        else:
            export_text = "(no export)\n"
        print("--- terminal\n" + screen + "--- run log")
        for event in events:
            print(json.dumps(event))
        print("--- export\n" + export_text)

    ai = [event for event in events if event["event"] == "ai_response"]
    duration = ai[0]["duration_s"] if ai else None
    print(f"exit code: {code}, duration_s: {duration}, export rows: {len(rows)}")
    if code == 0 and ai and ai[0]["status"] == "ok":
        print("Live check passed: AI response ok, every item accepted, export written.")
        return 0
    print("Live check failed: see the output above.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
