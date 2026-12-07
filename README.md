# Change Impact Assistant for Test Case Maintenance

Command: `impact-check`

[![tests](https://github.com/lcohen23/change-impact-assistant/actions/workflows/tests.yml/badge.svg)](https://github.com/lcohen23/change-impact-assistant/actions/workflows/tests.yml)

## What it is

When an application changes, a QA engineer has to find every existing test case the change affects, update those tests, and update the automation code behind them. Today that search is done from memory: it takes one to two weeks per round of changes, and affected tests still get missed. This tool starts the search from a checked list that the QA engineer reviews.

`impact-check` is a command-line tool that reads a change ticket (.txt) and a test library (.csv), makes one Claude API call, and checks every quote in the answer against the source files. A QA engineer reviews the results in the terminal, and the tool exports a CSV plus a JSON Lines run log. It was built for CEN 5035 using synthetic data only. The full design and validation report is [docs/Liam_Cohen_CEN5035_Final_Project_Report.pdf](docs/Liam_Cohen_CEN5035_Final_Project_Report.pdf), and the build specification is [docs/SPEC.md](docs/SPEC.md).

## Demo

[Recorded demo (YouTube)](https://www.youtube.com/watch?v=yFL8GvnulBs)

0:42 Normal run (T01) · 5:55 Reviewer corrections (T05, T02) · 9:07 Failure paths · 11:59 Removed list

To repeat it with your own key, see [Demo path](#demo-path).

## Architecture

![impact-check architecture: components C1 to C7 and control points 1 to 5](docs/images/architecture.png)

Legend: teal = presentation layer, blue = application layer, yellow = information layer, gray = outside the tool; numbered circles are control points (1 input validation, 2 timeout and error stop, 3 schema and quote check, 4 human review, 5 export gate).

- **C1 CLI Ingestion:** `src/impact_check/cli.py` parses the arguments, reads both files, applies the input rules and creates the run ID.
- **C2 Prompt Builder:** `src/impact_check/prompt_builder.py` combines the versioned prompt with the ticket text and each test's ID, title and steps.
- **C3 AI Analysis Client:** `src/impact_check/ai_client.py` reads the key, sends one request with a 50 s timeout, and returns the answer or a failure.
- **C4 Evidence Checker:** `src/impact_check/evidence.py` checks the answer's schema and every quote, and builds the review items and the removed list.
- **C5 Review Workbench:** `src/impact_check/review.py` shows the items in the terminal and records the decisions.
- **C6 Export Writer:** `src/impact_check/export.py` refuses to export until every item has a decision, then writes the CSV.
- **C7 Run Record and Log:** `src/impact_check/run_record.py` holds the run state and appends the log events.

Only C3 uses the network. Only C6 and C7 write files.

## Repository layout

```
src/impact_check/          the tool: cli.py (C1) to run_record.py (C7), config.py, models.py
src/impact_check/prompts/  the versioned AI prompt (impact_prompt_v1.md)
tests/                     211 pytest tests (test_stage1.py to test_stage6_scoring.py) and fixtures/
scripts/                   validation runner, scoring script, and evidence helpers
data/                      synthetic test library, 10 tickets, and the answer key (do not edit)
docs/                      final report, SPEC.md, images/, and evidence/ from each stage
.github/workflows/         CI: runs the tests on every push and pull request
```

## Requirements

- Python 3.10 or newer.
- An Anthropic API key, for real runs only. The tests do not need one.

## Install

Run these from the repository's root folder.

Windows (PowerShell):

```powershell
py -3 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

If PowerShell refuses to run `Activate.ps1`, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, then try again.

macOS or Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

Check the install with `impact-check --help`.

## Configuration

### API key

Windows (PowerShell). `setx` saves the key for new terminals only, so open a new terminal afterwards and activate the venv again:

```powershell
setx IMPACT_API_KEY "your-api-key"
```

macOS or Linux (this terminal only):

```bash
export IMPACT_API_KEY="your-api-key"
```

The tool reads the key only from `IMPACT_API_KEY`. The key never appears in its output, exports or logs.

### Model and prompt settings

The settings are in `src/impact_check/config.py`; `MODEL` and `PROMPT_VERSION` are also recorded in every run log:

| Setting | Value |
|---|---|
| `MODEL` | `claude-sonnet-5-5` |
| `PROMPT_VERSION` | `v1` (`src/impact_check/prompts/impact_prompt_v1.md`) |
| `TIMEOUT_SECONDS` | 50 (one request per run, no retries) |
| `EFFORT` | `medium` |
| `MAX_TOKENS` | 16000 |

A prompt change should get a new version number and a rerun of the validation (`scripts/run_validation.py`).

### Cost

A real run needs a paid Anthropic API key and costs about 2 cents per ticket; the 20 validation runs and earlier test calls cost $0.40 in total. Free without a key: installing, `pytest -q` (211 tests), `python scripts/score_validation.py` on the committed evidence, and the demo video.

## Run

The `--out` folder must already exist; the tool never creates folders. This runs ticket T01 against the sample library:

```
mkdir runs
impact-check --ticket data/tickets/T01.txt --library data/test_library.csv --out runs/T01.csv
```

The tool shows each suggested test (likely first, then possibly), then the uncovered items, then the list of items the evidence check removed. Type one command at each prompt:

| Command | What it does |
|---|---|
| `accept` or `a` | Accept the item. |
| `reject` or `r` | Reject the item. Rejected items are never exported. |
| `change` or `c` | Accept a test with the other action (update becomes retire, or the reverse). |
| `add <test id>` | Add a library test the AI did not list; you then choose update or retire. Works at any prompt. |
| `finish` | At the last prompt: export. |
| `quit` or `q` | Stop without exporting. |

Commands ignore case; test IDs are case-sensitive. Each item gets one decision, and decisions are final. If the export file already exists, the tool asks before replacing it (`y`), or asks for another path (`n`).

Output files:

- `runs/T01.csv`, the export: one row per accepted test, added test and accepted uncovered item, with the columns `run_id, type, test_id, title, status, action, automation_file, reason, ticket_quote, step_quotes`. It is UTF-8 with a byte order mark.
- `runs/T01.log.jsonl`, the run log, next to the export: one JSON object per line, holding IDs, statuses, counts and timings. It never holds ticket text, test steps, quotes or reasons.

Exit codes:

| Code | Meaning |
|---|---|
| 0 | Export written |
| 1 | Input or credential error |
| 2 | AI service or schema failure |
| 3 | Run stopped before export (quit, Ctrl+C, or end of input) |

### Demo path

These steps repeat the demo with your own key and the sample data. Each run uses `--library data/test_library.csv` and `--out runs/<ticket>.csv` unless the step says otherwise, for example `impact-check --ticket data/tickets/T05.txt --library data/test_library.csv --out runs/T05.csv`. Steps 1 to 5 each make one paid API call; steps 6 to 8 cost nothing.

1. T01: accept some items and reject others, type `finish`, then open `runs/T01.csv` and `runs/T01.log.jsonl`.
2. T05: at TC-26, type `change` to make its action retire.
3. T02: at the last prompt, type `add TC-39`, then choose `update` or `retire`.
4. T03: the review shows "No affected tests found" in place of the test items.
5. T06: type `quit` at the first prompt: exit 3 and no export (the run log is still written).
6. T01 with `--library data/missing.csv`, a file that does not exist: exit 1.
7. T01 with `IMPACT_API_KEY` set to "": exit 1, and nothing is sent.
8. T01 with `IMPACT_API_KEY` set to "not-a-key": the API refuses the key (HTTP 401), exit 2, no export.
9. The removed list: no item was removed in the 20 live validation runs, so see [docs/evidence/stage4_review_transcript.txt](docs/evidence/stage4_review_transcript.txt), a scripted test session with a saved fake AI answer, which shows three removed items.

For steps 7 and 8, set the variable in the current terminal only (`$env:IMPACT_API_KEY = "not-a-key"` in PowerShell, `export IMPACT_API_KEY="not-a-key"` on macOS or Linux), then set your real key again.

## Tests

```
pytest -q
```

The tests need no API key and no network. `tests/conftest.py` blocks network connections and replaces the Anthropic client and the key with fakes. CI runs the tests on every push to `main` and every pull request, on Ubuntu and Windows with Python 3.10 and 3.14 (`.github/workflows/tests.yml`).

## Sample data

- `data/test_library.csv`: 50 synthetic test cases for TaskTrail, a fictional app.
- `data/tickets/`: 10 change tickets, `T01.txt` to `T10.txt`.
- `data/answer_key/`: the expected tests and uncovered items for each ticket, with the scoring rules in `SCORING.md`. Only `scripts/score_validation.py` reads it; the tool never does.

Do not edit anything in `data/`: these are fixed inputs and the hand-written answer key.

## Validation results

Each ticket was run twice (run1 and run2), accepting every item. The results below are from run1:

| Measure | Target | Result (run1) | Met? |
|---|---|---|---|
| Recall (FR-03) | ≥ 80% | 12/14 (86%) | Met |
| Precision (FR-03) | ≥ 60% | 12/26 (46%) | Not met |
| Uncovered items found (FR-06) | ≥ 80% | 11/45 (24%) | Not met |
| Exported quotes that pass the recheck (NFR-03) | 100% | 61/61 (100%) | Met |
| Reasons over 25 words (NFR-05) | 0 | 1 of 26 (longest 30) | Not met |
| Slowest time to first review prompt (NFR-06) | ≤ 60 s | 13.54 s | Met |
| S1: normal ticket (T01) | "Remember me" test retired; SMS or app choice listed as uncovered; export written | Retired: yes; choice listed: no; exit 0, export written: yes | Not met |
| S3: no affected tests (T03) | "No affected tests found" shown | Shown | Met |
| S4: invalid key (T01) | Exit 2, no export | Exit 2, no export | Met |

**Manual review after scoring (reported separately):** In a review of the tool's 14 extra tests, 6 were judged affected. Counting those, precision would be 18/26 (69%). The results above do not change.

Full results: [docs/evidence/stage6/results.md](docs/evidence/stage6/results.md). Manual review: [docs/evidence/stage6/extras_review.md](docs/evidence/stage6/extras_review.md).

To reproduce:

```
python scripts/run_validation.py
python scripts/score_validation.py
```

- `scripts/run_validation.py` makes 20 paid API calls (10 tickets, 2 rounds), needs `IMPACT_API_KEY`, and replaces the files in `docs/evidence/stage6/run1/` and `run2/`. `python scripts/run_validation.py --s4` reruns S4.
- `scripts/score_validation.py` runs locally with no API calls and rewrites `results.md` and `results.json`.

## Limitations

- Precision (12/26, 46%) and uncovered items found (11/45, 24%) are below their targets of 60% and 80%.
- Group agreement is 6/12 (50%): for half of the tests it found, the tool chose a different group (likely or possibly) from the answer key.
- The removed list has only been exercised by the tests: no item was removed in the 20 validation runs.
- Runs vary: run2 listed different tests from run1 for 4 of the 10 tickets.
- The data is synthetic, and the answer key is one reviewer's judgement.
- Excel may treat a cell that starts with `-`, `=`, `+` or `@` as a formula and show an error instead of the text. Open the export in a text editor, or import it into Excel as text.

## Links

- Report: [Final Project Report (PDF)](docs/Liam_Cohen_CEN5035_Final_Project_Report.pdf)
- Demo: [recorded demo (YouTube)](https://www.youtube.com/watch?v=yFL8GvnulBs)
- License: MIT, see [LICENSE](LICENSE)
- Contributing: [CONTRIBUTING.md](CONTRIBUTING.md)
