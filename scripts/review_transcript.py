"""Stage 4 evidence: run one scripted review session and save it as a transcript.

Runs impact-check (cli.main) in this process on the fixture ticket and library in tests/fixtures/
(never on data/). A saved fake AI response stands in for the Claude API: nothing is sent and no
key is needed. The answers below are typed at the review prompts and shown after each prompt, as
a terminal shows them. Writes the screen, the exit code, the run log and the word count of each
reason shown to docs/evidence/stage4_review_transcript.txt.

    python scripts/review_transcript.py
"""

import contextlib
import io
import json
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

from impact_check import ai_client, cli

ROOT = Path(__file__).resolve().parents[1]
TICKET = "tests/fixtures/ticket_valid.txt"
LIBRARY = "tests/fixtures/library_valid.csv"
RESPONSE = "tests/fixtures/ai_responses/review_session.json"
TRANSCRIPT = ROOT / "docs" / "evidence" / "stage4_review_transcript.txt"

# change TC-02, reject TC-03, accept U1; two refused adds; add TC-01 from the removed list; quit.
ANSWERS = ["change", "reject", "accept", "add TC-07", "add TC-02", "add TC-01", "update", "quit"]


class FakeAnthropic:
    """Stands in for anthropic.Anthropic: returns the saved response. Nothing is sent."""

    def __init__(self, **kwargs):
        self.messages = self

    def create(self, **kwargs):
        text = (ROOT / RESPONSE).read_text(encoding="utf-8")
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=text)])


class Keyboard:
    """Stands in for the keyboard: gives input() one answer per prompt and puts it on the screen,
    as a terminal echoes what is typed. After the last answer: end of input."""

    def __init__(self, answers):
        self.answers = list(answers)

    def readline(self):
        if not self.answers:
            return ""
        answer = self.answers.pop(0)
        sys.stdout.write(answer + "\n")
        return answer + "\n"


def main() -> int:
    os.chdir(ROOT)  # the input paths are typed relative to the repo root
    os.environ[ai_client.API_KEY_VARIABLE] = "fake-key-not-sent"  # this process only; the fake never sends it
    ai_client.anthropic.Anthropic = FakeAnthropic
    sys.stdin = Keyboard(ANSWERS)

    screen = io.StringIO()
    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder) / "review_session.csv"
        with contextlib.redirect_stdout(screen), contextlib.redirect_stderr(screen):
            code = cli.main(["--ticket", TICKET, "--library", LIBRARY, "--out", str(out)])
        log = out.with_name("review_session.log.jsonl").read_text(encoding="utf-8")
        exported = out.exists()

    # A reason line follows the first line of its item, which starts with the test ID.
    lines = screen.getvalue().splitlines()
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
        + screen.getvalue()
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
