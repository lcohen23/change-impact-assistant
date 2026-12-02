"""Stage 4 evidence: run one scripted review session and save it as a transcript.

Runs impact-check in this process on the fixture ticket and library, with a saved fake AI response
instead of the Claude API (see fake_session.py: no network call, no key needed). Writes the screen,
the exit code, the run log and the word count of each reason shown to
docs/evidence/stage4_review_transcript.txt.

    python scripts/review_transcript.py
"""

import sys
import tempfile
from pathlib import Path

from fake_session import LIBRARY, ROOT, TICKET, run_session

RESPONSE = "tests/fixtures/ai_responses/review_session.json"
TRANSCRIPT = ROOT / "docs" / "evidence" / "stage4_review_transcript.txt"

# change TC-02, reject TC-03, accept U1; two refused adds; add TC-01 from the removed list; quit.
ANSWERS = ["change", "reject", "accept", "add TC-07", "add TC-02", "add TC-01", "update", "quit"]


def main() -> int:
    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder) / "review_session.csv"
        code, screen = run_session(RESPONSE, ANSWERS, str(out))
        log = out.with_name("review_session.log.jsonl").read_text(encoding="utf-8")
        exported = out.exists()

    # A reason line follows the first line of its item, which starts with the test ID.
    lines = screen.splitlines()
    word_counts = [
        f"{lines[n - 1].split(' | ')[0]}: {len(line.removeprefix('Reason: ').split())} words"
        for n, line in enumerate(lines)
        if line.startswith("Reason: ")
    ]

    TRANSCRIPT.parent.mkdir(exist_ok=True)
    TRANSCRIPT.write_text(
        "Stage 4 evidence: one scripted review session (C5)\n"
        "\n"
        f"Ticket:   {TICKET}\n"
        f"Library:  {LIBRARY}\n"
        f"AI reply: {RESPONSE} (saved fake response; no network call)\n"
        "Made by:  python scripts/review_transcript.py\n"
        "Typed answers appear after each prompt, as a terminal shows them.\n"
        "\n"
        f"--- terminal: impact-check --ticket {TICKET} --library {LIBRARY} --out <temp folder>/review_session.csv\n"
        + screen
        + f"\n--- exit code: {code}\n"
        + f"--- export written: {'yes' if exported else 'no'}\n"
        + "\n--- run log (review_session.log.jsonl)\n"
        + log
        + "\n--- reason word counts (words = runs of non-space characters; prompt limit 25)\n"
        + "\n".join(word_counts)
        + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(f"Wrote {TRANSCRIPT.relative_to(ROOT)} (exit code {code})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
