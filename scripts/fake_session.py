"""Shared by the evidence scripts: run impact-check (cli.main) in this process on the fixture ticket
and library in tests/fixtures/ (never on data/). A saved fake AI response stands in for the Claude
API: nothing is sent and no key is needed. Scripted answers are typed at the prompts and shown after
each prompt, as a terminal shows them.
"""

import contextlib
import io
import os
import sys
from pathlib import Path
from types import SimpleNamespace

from impact_check import ai_client, cli

ROOT = Path(__file__).resolve().parents[1]
TICKET = "tests/fixtures/ticket_valid.txt"
LIBRARY = "tests/fixtures/library_valid.csv"


class _FakeAnthropic:
    """Stands in for anthropic.Anthropic: returns the saved response. Nothing is sent."""

    reply = ""

    def __init__(self, **kwargs):
        self.messages = self

    def create(self, **kwargs):
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=self.reply)])


class _Keyboard:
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


def run_session(response: str, answers: list[str], out: str) -> tuple[int, str]:
    """Run impact-check with the saved response (a path under the repo root) and these answers,
    exporting to out. Paths are relative to the repo root, as typed there.
    Returns (exit code, everything the terminal showed).
    """
    os.chdir(ROOT)
    os.environ[ai_client.API_KEY_VARIABLE] = "fake-key-not-sent"  # this process only; the fake never sends it
    _FakeAnthropic.reply = (ROOT / response).read_text(encoding="utf-8")
    ai_client.anthropic.Anthropic = _FakeAnthropic
    sys.stdin = _Keyboard(answers)
    screen = io.StringIO()
    with contextlib.redirect_stdout(screen), contextlib.redirect_stderr(screen):
        code = cli.main(["--ticket", TICKET, "--library", LIBRARY, "--out", out])
    return code, screen.getvalue()
