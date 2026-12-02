"""Stage 5 evidence: run one full scripted run, review through export, and save its outputs.

Runs impact-check in this process on the fixture ticket and library, with a saved fake AI response
instead of the Claude API (see fake_session.py: no network call, no key needed). The export and its
run log are written straight into docs/evidence/stage5/, and the terminal transcript next to them:

    stage5_transcript.txt   what the terminal showed, and the exit code
    stage5_run.csv          the export
    stage5_run.log.jsonl    the run log

    python scripts/export_evidence.py
"""

import sys

from fake_session import LIBRARY, ROOT, TICKET, run_session

RESPONSE = "tests/fixtures/ai_responses/review_session.json"
FOLDER = "docs/evidence/stage5"
OUT = f"{FOLDER}/stage5_run.csv"
LOG = f"{FOLDER}/stage5_run.log.jsonl"
TRANSCRIPT = ROOT / FOLDER / "stage5_transcript.txt"

# change TC-02 (retire -> update), reject TC-03, accept U1, add TC-01 from the removed list, export.
ANSWERS = ["change", "reject", "accept", "add TC-01", "update", "finish"]


def main() -> int:
    (ROOT / FOLDER).mkdir(parents=True, exist_ok=True)
    for old in (OUT, LOG):  # start fresh: no overwrite question, and a log with this run only
        (ROOT / old).unlink(missing_ok=True)
    code, screen = run_session(RESPONSE, ANSWERS, OUT)

    TRANSCRIPT.write_text(
        "Stage 5 evidence: one full run, review through export (C5, C6)\n"
        "\n"
        f"Ticket:   {TICKET}\n"
        f"Library:  {LIBRARY}\n"
        f"AI reply: {RESPONSE} (saved fake response; no network call)\n"
        "Made by:  python scripts/export_evidence.py\n"
        "Typed answers appear after each prompt, as a terminal shows them.\n"
        f"The export and the run log are next to this file: {OUT}, {LOG}\n"
        "\n"
        f"--- terminal: impact-check --ticket {TICKET} --library {LIBRARY} --out {OUT}\n"
        + screen
        + f"\n--- exit code: {code}\n",
        encoding="utf-8",
        newline="\n",
    )
    print(f"Wrote {FOLDER}/ (exit code {code})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
