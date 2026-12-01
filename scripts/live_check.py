"""Stage 3 live check: one real call to the Claude API. Not a pytest test (it costs money and needs a key).

Runs impact-check on the small fixture ticket and library in tests/fixtures/ (never on data/),
with the export folder in a temporary directory, then prints the exit code, the command's output
and the run log. Needs IMPACT_API_KEY in the environment; the key itself is never printed.

    python scripts/live_check.py
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TICKET = ROOT / "tests" / "fixtures" / "ticket_valid.txt"
LIBRARY = ROOT / "tests" / "fixtures" / "library_valid.csv"


def main() -> int:
    if not os.environ.get("IMPACT_API_KEY", "").strip():
        print("IMPACT_API_KEY is not set: nothing was sent.")
        return 1

    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder) / "live_check.csv"
        command = [sys.executable, "-m", "impact_check.cli", "--ticket", str(TICKET), "--library", str(LIBRARY), "--out", str(out)]
        # Since Stage 4 the run ends in review. stdin=DEVNULL gives end of input at the first prompt
        # (exit 3) instead of waiting for a reviewer. The tool writes its output as UTF-8.
        completed = subprocess.run(
            command, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8"
        )
        print(f"exit code: {completed.returncode}")
        print("--- stdout\n" + completed.stdout + "--- stderr\n" + completed.stderr + "--- run log")
        log = out.with_name("live_check.log.jsonl")
        events = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
        for event in events:
            print(json.dumps(event))

    ai = [event for event in events if event["event"] == "ai_response"]
    if ai and ai[0]["status"] == "ok":
        print(f"\nLive check passed: status ok, duration_s {ai[0]['duration_s']}")
        return 0
    print("\nLive check failed: see the output above.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
