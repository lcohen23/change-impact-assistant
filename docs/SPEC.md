# impact-check: build specification

Condensed from the A2 Solution Design Report (Sections 4 to 8). Section and requirement IDs refer to that report. If this file and the report disagree, stop and ask.

## 1. Command (I1, FR-01)

```
impact-check --ticket <file.txt> --library <file.csv> --out <file.csv>
```

- Credential: environment variable `IMPACT_API_KEY` only. Never print it, log it, or write it to any file (NFR-02).
- Exit codes: `0` export written; `1` input or credential error; `2` AI service or schema failure; `3` run stopped before export (quit, Ctrl+C, or end of input).
- Missing or invalid arguments: print usage, exit 1, write no log (no export folder is known yet).
- `--out` is also invalid if its folder does not exist or it names a folder: print usage, exit 1, write no log. No folder is created.
- `--out` is also invalid if it, or its run log (Section 9), resolves to the ticket or library file: print usage, exit 1, write no log (NFR-08).

## 2. Inputs (FR-02)

- Ticket: UTF-8 plain text file.
- Library: UTF-8 CSV with header columns `id, title, steps, automation_file`. Extra columns are ignored. A `steps` cell holds numbered steps separated by newlines. `automation_file` may be blank (manual test).
- A UTF-8 byte order mark at the start of the ticket or library is ignored.
- Stop with a message naming the problem, exit 1, and log `input_error` if:
  1. the ticket is empty or whitespace only;
  2. a required column is missing (name the column);
  3. the library has no test rows;
  4. a test ID repeats (name the ID);
  5. a test ID is empty (message `row N has an empty id`, where the header is row 1).
- A ticket or library file that is missing, cannot be read, or is not UTF-8, or a library that cannot be parsed as CSV, is also an input error: message naming the file, exit 1, log `input_error`.
- More than 50 tests: continue with a warning that the 60-second target (NFR-06) only covers up to 50.
- Input files are never modified (NFR-08).

## 3. Data structures (Section 7.3)

| Structure | Fields | Notes |
|---|---|---|
| Ticket | file_name, text | Source for every ticket quote |
| TestCase | id, title, steps, automation_file | Source for every step quote. automation_file is never sent to the AI |
| Candidate | test_id, group (`likely`, `possibly`), action (`update`, `retire`), reason, ticket_quote, step_quotes | Parsed from the AI response |
| UncoveredItem | item_id (`U1`, `U2`, ...), ticket_quote | Parsed from the AI response |
| ReviewItem | item_id, kind (`test`, `uncovered`, `added`), candidate fields, title, automation_file, verified_step_count, status, final_action | Created only by C4. Title and automation_file are copied from the TestCase, never from the AI |
| RemovedItem | item_id, test_id, reason (`ticket quote not found`, `step quote not found`, `unknown test ID`) | Shown in review; enters the export only if the reviewer adds it |
| LogEvent | time, run_id, event, event fields | IDs and statuses only (NFR-10) |

A blank automation_file is shown and exported as `none` (FR-05).

## 4. Components (Section 7.2)

| ID | Module | Responsibility |
|---|---|---|
| C1 | `cli.py` | Parse arguments, read both files, apply FR-02 rules, create the run ID |
| C2 | `prompt_builder.py` | Combine the versioned prompt with the ticket text and each test's ID, title, steps |
| C3 | `ai_client.py` | Read the credential, send one request, enforce the 50 s timeout, return the raw response or a failure |
| C4 | `evidence.py` | Validate the schema, check every quote, build ReviewItems and RemovedItems, order groups |
| C5 | `review.py` | Terminal review: show items, record decisions |
| C6 | `export.py` | Export gate, write the CSV |
| C7 | `run_record.py` | Hold run state in memory, append log events |

Only C3 uses the network. Only C6 and C7 write files. Only C4 creates ReviewItems. Only C5 changes their status.

## 5. AI request and response (I2, NFR-07, NFR-09)

- One request per run to one named model, set in `src/impact_check/config.py`. The prompt lives in `src/impact_check/prompts/` with a version number (package data, loaded with `importlib.resources`); both are recorded in `run_started`.
- The request holds only: the prompt, the ticket text, and each test's ID, title, and steps.
- The prompt must: define the two groups (likely: a step performs or checks the changed behavior; possibly: a step depends on it without performing it); state the login rule (a generic "Log in as..." setup step does not count for login or password changes; only steps that work the login page itself count); limit reasons to 25 words; require quotes copied word for word; require each step quote to be one step only.
- Timeout 50 seconds. No automatic retry. On error, timeout, or schema failure: message naming the cause, no partial results, no export, log `ai_response` with the status, exit 2.
- Request settings, in `config.py`: effort `medium` (`output_config.effort`; the model's adaptive thinking stays on), `max_tokens` 16000 (one non-streaming request), timeout 50 s, `max_retries` 0.
- Response schema (anything else fails):

```json
{ "affected_tests": [ { "test_id": "TC-04", "group": "likely",
                        "action": "update", "reason": "...",
                        "ticket_quote": "...", "step_quotes": ["...", "..."] } ],
  "uncovered":      [ { "ticket_quote": "..." } ] }
```

`group` must be `likely` or `possibly`; `action` must be `update` or `retire`; `step_quotes` must be a non-empty list of strings.

## 6. Evidence check (C4, NFR-03, Section 7.5)

1. Normalize before matching: collapse every run of whitespace to one space and strip ends; map curly and variant double quotes to `"` and curly and variant single quotes and apostrophes to `'`. Matching is otherwise exact and case-sensitive.
2. A ticket quote must appear in the normalized ticket text. Each step quote must fit inside one normalized step of that same test (one line of the steps cell), so a quote that runs across two steps is not found. The test ID must exist in the library. An empty quote counts as not found.
3. If any check fails, the whole item goes to the removed list with its reason. Partly supported items are never kept.
4. Uncovered items need their ticket quote found; otherwise they are removed with reason `ticket quote not found`.
5. Duplicate test ID: keep the first, log the duplicate.
6. verified_step_count = number of distinct step quotes that passed.
7. Order within each group: verified_step_count descending, then test ID ascending.
8. If no test item survives: show "No affected tests found" and continue to review (uncovered items and the removed list are still shown).

## 7. Review (C5, FR-07, NFR-04, NFR-05)

- Order shown: likely, possibly, uncovered, then the removed list. The review starts with the first item; there is no count summary.
- Each item on consecutive lines, blank line between items: first line with test ID, title, group, action, automation file; then the reason, the ticket quote, and each step quote on its own line. Uncovered items: the same, with the ticket quote only. Reasons are shown as the AI wrote them, never cut. Line breaks and runs of spaces inside a reason or quote are shown as one space, so each stays on one line. If no test item survived, "No affected tests found" is shown in their place and the review continues.
- Commands: accept, reject, change action (update to retire or back), add `<test id>`, quit. Typed as `accept` or `a`, `reject` or `r`, `change` or `c`, `add <test id>`, `quit` or `q`, and `finish` at the last prompt. Commands ignore case and surrounding spaces; test IDs are case-sensitive. A command followed by other text is refused.
- A test item takes accept, reject, or change action. Change action flips update and retire and sets `accepted with changed action`. An uncovered item takes accept or reject. Each item gets one decision, and decisions are final within a run.
- After the last item, the removed list is shown (test ID, the title if the ID is in the library, the removal reason); then the reviewer adds tests or finishes.
- `add <test id>` is allowed at any prompt. An added test must exist in the library and must not already be in the main list (which includes rejected items and tests added earlier); otherwise refuse and prompt again. The reviewer chooses the added test's action (update or retire). Its ReviewItem is built by C4 (Section 4), with title and automation_file from the library and no AI reason or quotes.
- Statuses: `suggested` to `accepted`, `accepted with changed action`, or `rejected`. Added tests start as `added by reviewer`. No other transitions.
- `quit` at any prompt, or end of input: no export, log `run_ended` with outcome `quit`, exit 3.
- Ctrl+C at any point of the run, including while waiting for the AI: a message, no traceback, no export, `run_ended` with outcome `quit` once the log exists, exit 3.
- Each decision is logged as `decision` (item_id, status, final_action); `final_action` is empty for a rejected item and for every uncovered item. An added test is logged as `added` (test_id), then `decision` (status `added by reviewer` and the chosen action). If a log write fails during review: message naming the log path, no export, exit 1.
- stdout and stderr are written as UTF-8, with characters that cannot be encoded replaced, so redirected output cannot crash the run.
- C5 takes its input and output as parameters, so a review session can be scripted in tests.

## 8. Export (C6, FR-08, I3)

- Refuse to write while any item is `suggested`.
- Columns: `run_id, type, test_id, title, status, action, automation_file, reason, ticket_quote, step_quotes`. `type` is `test`, `added`, or `uncovered`. Step quotes joined with ` | `. Fields that do not apply are empty.
- Rows: accepted tests (with final action), added tests, accepted uncovered items. Never rejected items. The AI is not called.
  - Order: accepted test items in review order (`accepted` or `accepted with changed action`), then added tests, then accepted uncovered items.
  - Test and added rows: title and automation_file from the library (`none` for a manual test, FR-05); `action` is the final action.
  - Test rows: reason, ticket quote and step quotes as checked by C4.
  - Added rows: status `added by reviewer`; reason, ticket_quote and step_quotes empty, so the AI's text for a removed test never reaches the export (NFR-03).
  - Uncovered rows: `run_id`, `type`, `status` (`accepted`) and `ticket_quote` only; other fields empty.
- If nothing is accepted or added, the export holds the header row only; the run still succeeds.
- The file is UTF-8 with a byte order mark (`utf-8-sig`), so Excel reads it as UTF-8. It is written to a new temporary file in the same folder, which then replaces the export path in one step: a failed write never leaves a partial file and never harms an existing file.
- If the export file already exists: ask to overwrite (`y`) or not (`n`, then ask for another path).
- If the path cannot be written: say why, ask for another path, keep all decisions.
- A path typed at the prompt gets the `--out` checks (its folder exists, it is not a folder, it is not the ticket or library) and may not be the run log. Surrounding double quotes are removed.
- `quit` (or `q`), Ctrl+C, or end of input at an export prompt: no export, `run_ended` with outcome `quit`, exit 3.
- The run log stays at its first path, next to `--out`, wherever the export goes.
- Success: print the export path and the log path, log `run_ended` with outcome `exported`, exit 0.

## 9. Run log (C7, I4, NFR-10)

- File: same folder as the export, named `<export stem>.log.jsonl` (for `results/t01.csv`, the log is `results/t01.log.jsonl`). One JSON object per line, appended.
- Every line has `time` (ISO 8601), `run_id`, `event`.
- Events: `run_started` (model, prompt_version, ticket_file, library_file, test_count), `input_error` (reason), `ai_response` (status `ok` | `error` | `timeout` | `schema_error`, duration_s), `candidate` (test_id, group, action), `removed` (item_id, test_id, reason), `duplicate` (test_id), `decision` (item_id, status, final_action), `added` (test_id), `run_ended` (outcome `exported` | `failed` | `quit`, counts).
- `duplicate` is a small addition to the I4 list, for the Section 7.5 rule "logs the duplicate".
- `run_ended` counts always holds these nine whole numbers, filled as far as the run got (all zero for a run that fails before the AI answers): `tests_suggested` (test items that passed the evidence check), `uncovered_suggested` (uncovered items that passed it), `removed`, `duplicates`, `accepted` (decisions `accepted`, test and uncovered items), `accepted_changed`, `rejected`, `added`, `exported_rows` (data rows in the export, header not counted; 0 unless exported).
- Never log ticket text, test steps, quotes, reasons, or credentials.
- A `test_id` or `item_id` is logged as written only if it matches `^[A-Za-z0-9._-]{1,32}$` (an empty ID stays empty); any other value is logged as `<invalid id>`.
- `run_ended` is written on every exit path once the log exists.
- If the log cannot be opened or written: print a message naming the log path, exit 1, no traceback. The first line is written before any analysis, so the run stops before the AI is called. No `run_ended` is attempted on a log that has failed.
- A missing or blank `IMPACT_API_KEY` is logged as `input_error` (reason `IMPACT_API_KEY is not set`) after `run_started`; nothing is sent, the run ends `failed`, exit 1.
- An answer that stops at `max_tokens` or is a refusal is logged as `ai_response` with status `error`, and the message names the stop reason; exit 2.

## 10. Build stages (Section 8.1)

| Stage | Build | Evidence to finish |
|---|---|---|
| 0 | Synthetic data and answer key | Done: `data/` |
| 1 | C7, C1 | Tests for each FR-02 rejection; `run_started` and `input_error` in the log |
| 2 | C4 with saved sample AI responses | Tests for schema failure, unmatched quotes, unknown IDs, duplicates, ordering, empty result |
| 3 | C2, C3 | One live call returns valid JSON; simulated error, timeout, and missing credential each stop the run; duration recorded; request holds only allowed fields; no credential in the repo |
| 4 | C5 | Transcript: accept, reject, change action, add from the removed list, quit; reason word counts |
| 5 | C6 | Export gate test; export fields match the library; input file checksums unchanged after a run |
| 6 | End-to-end validation | Accuracy table, timing table, repeated-run comparison, scenarios S1 to S4 (scoring rules: `data/answer_key/SCORING.md`) |

## 11. Changes during implementation

Agreed at the Stage 1 review (2026-11-29).

- **Section 1, `--out` folder must exist:** the log goes in the export folder from the first event, so a bad folder is caught before the run starts, and the tool never creates folders.
- **Section 1, `--out` on an input file:** writing the export or the log over the ticket or library would modify an input, which NFR-08 forbids.
- **Section 1, exit 3:** Ctrl+C now stops the run at any point, including while waiting for the AI, so exit 3 means the run stopped before export, not only that the reviewer quit (agreed at the Stage 4 review).
- **Section 2, byte order mark ignored:** Excel's "CSV UTF-8" export starts with one, and without this the first column would not match `id`, so a valid library would be rejected.
- **Section 2, rule 5 (empty id):** a test with no ID cannot be named by the AI, matched by the evidence check, or added by the reviewer.
- **Section 2, missing, unreadable or non-UTF-8 files:** the four rules did not cover a file that cannot be read; this gives a named message and an `input_error` line instead of a crash.
- **Section 2, library not valid CSV:** a file the CSV reader cannot parse gets the same named message and `input_error` line instead of a crash.
- **Section 5, prompt in the package:** a regular `pip install .` must find the prompt, so it ships as package data in `src/impact_check/prompts/` instead of a top-level `prompts/` folder (agreed at the Stage 3 review).
- **Section 5, 50-second timeout:** it is the SDK's wait timeout on the request (`timeout=50`), not a strict stopwatch on the whole call (agreed at the Stage 3 review).
- **Section 6, rule 2 (step quote fits one step):** the prompt requires one step per quote, and matching against the whole steps cell would let a quote that runs across two steps pass (agreed at the Stage 2 review).
- **Section 7, decisions are final:** "no other transitions" allows one decision per item, which settles A2 open question Q3 (set for Stage 4).
- **Section 7, change action accepts the item:** the spec's only status for it is `accepted with changed action`, so change is one step; an uncovered item has no action and takes only accept or reject (set for Stage 4).
- **Section 7, removed list, then add or finish:** adding from the removed list needs a prompt after it is shown; that prompt also lets the reviewer add any library test, and `add` works at every other prompt too (set for Stage 4).
- **Section 7, action for an added test:** an added test has no AI suggestion, so the reviewer chooses update or retire (set for Stage 4).
- **Section 7, end of input:** it stops the review like `quit`, so a review with no one typing never exports and still ends its log with `run_ended` (set for Stage 4).
- **Section 7, Ctrl+C at any point:** Ctrl+C while loading or waiting for the AI gave a traceback; it now stops the run like `quit` wherever it comes (agreed at the Stage 4 review).
- **Section 7, reasons in full and "No affected tests found":** the reviewer judges what the AI actually wrote, so a reason over 25 words is shown, not cut; Section 6 rule 8's message appears where the test items would be (set for Stage 4).
- **Section 7, one line per reason and quote:** a ticket quote may span a line break in the ticket, and showing it as written would break the one-line-per-quote layout (agreed at the Stage 4 review).
- **Section 7, typed commands and shortcuts:** the spec named the commands but not what is typed; one-letter forms make review faster; test IDs keep their case because the library is matched exactly (agreed at the Stage 4 review).
- **Section 7, rejected and added tests count as listed:** decisions are final, so a rejected test cannot come back through `add`, and a test cannot be added twice (agreed at the Stage 4 review).
- **Section 7, added items built by C4:** Section 4 says only C4 creates ReviewItems, so C5 asks C4 to build an added test's item (agreed at the Stage 4 review).
- **Section 7, `added` then `decision`:** `added` has no action field, so the `decision` event keeps the chosen action in the log and gives every item exactly one `decision` (agreed at the Stage 4 review).
- **Section 7, empty `final_action`:** a rejected item is never exported and an uncovered item has no action, so neither has a final action (agreed at the Stage 4 review).
- **Section 7, no count summary:** the Stage 3 count line was a stand-in for review; the items themselves now show what was suggested (agreed at the Stage 4 review).
- **Section 7, UTF-8 output:** on Windows, redirected output uses the local code page, and one character from the AI outside it would crash the run (agreed at the Stage 4 review).
- **Section 7, log failure during review:** the Section 9 rule also applies during review: message naming the log path, no export, exit 1 (set for Stage 4).
- **Section 7, scripted input and output:** C5 takes its input and output as parameters so tests can script a session without a terminal (set for Stage 4).
- **Section 8, rows in detail and header-only export:** the spec named the row kinds but not their order or fields; added rows carry no AI text because any the AI gave failed the evidence check, and an export with no rows is still a complete answer (set for Stage 5).
- **Section 8, UTF-8 with a byte order mark:** without it, Excel opens a UTF-8 CSV in the local code page and garbles curly quotes and other non-ASCII text (set for Stage 5).
- **Section 8, no partial file:** writing a temporary file and then replacing the export in one step means a failed write leaves nothing behind and never damages an existing file (set for Stage 5).
- **Section 8, existing file and other paths:** an existing file is replaced only after a yes; a new path gets the `--out` checks, and may not be the run log, because the log stays at its first path (set for Stage 5).
- **Section 8, quit at an export prompt:** it stops the run like `quit` in review: no export, exit 3 (set for Stage 5).
- **Section 8, cells Excel may read as formulas:** Excel may read a cell that starts with `-`, `=`, `+` or `@` as a formula and show an error instead of the text (for example a ticket quote copied with a bullet's leading dash, as in T01 and T04). The CSV itself is correct; the text is kept exactly as written so every quote still matches its source (NFR-03) (agreed at the Stage 5 review).
- **Section 9, counts:** Stage 1 left `counts` empty; every `run_ended` now carries the nine counts, so each run's log shows how far it got (set for Stage 5).
- **Section 9, log cannot be written:** the spec did not say what happens then; stopping before analysis means no run goes unrecorded, and the user sees the path instead of a traceback.
- **Section 9, `<invalid id>`:** an unknown test ID comes from the AI and may be free text, so only values shaped like an ID reach the log (agreed at the Stage 2 review).
- **Section 9, missing key as `input_error`:** the event list has no credential event, and Section 1 already puts credential errors under exit 1 (agreed at the Stage 3 review).
- **Section 9, cut-off or refused answer as `error`:** the cause is the stop reason, not the schema, so reporting it as `schema_error` would name the wrong cause (agreed at the Stage 3 review).
- **Section 10, Stage 6 runs accept every item by script:** each validation run answers accept at every review item and finish at the last prompt, so the export holds every item that passed the quote check and can be scored; the human review part of the scenarios is shown in the demo instead (set for Stage 6).
- **Section 10, S4 uses a real invalid key:** S4 runs T01 once with `IMPACT_API_KEY` set to a value that is not a key, so the real API refuses it with HTTP 401 and the real error path is shown (exit 2, `ai_response` error, no export) at no cost (set for Stage 6).
