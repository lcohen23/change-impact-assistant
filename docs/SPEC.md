# impact-check: build specification

Condensed from the A2 Solution Design Report (Sections 4 to 8). Section and requirement IDs refer to that report. If this file and the report disagree, stop and ask.

## 1. Command (I1, FR-01)

```
impact-check --ticket <file.txt> --library <file.csv> --out <file.csv>
```

- Credential: environment variable `IMPACT_API_KEY` only. Never print it, log it, or write it to any file (NFR-02).
- Exit codes: `0` export written; `1` input or credential error; `2` AI service or schema failure; `3` reviewer quit before export.
- Missing or invalid arguments: print usage, exit 1, write no log (no export folder is known yet).

## 2. Inputs (FR-02)

- Ticket: UTF-8 plain text file.
- Library: UTF-8 CSV with header columns `id, title, steps, automation_file`. Extra columns are ignored. A `steps` cell holds numbered steps separated by newlines. `automation_file` may be blank (manual test).
- Stop with a message naming the problem, exit 1, and log `input_error` if:
  1. the ticket is empty or whitespace only;
  2. a required column is missing (name the column);
  3. the library has no test rows;
  4. a test ID repeats (name the ID).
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

- One request per run to one named model, set in `src/impact_check/config.py`. The prompt lives in `prompts/` with a version number; both are recorded in `run_started`.
- The request holds only: the prompt, the ticket text, and each test's ID, title, and steps.
- The prompt must: define the two groups (likely: a step performs or checks the changed behavior; possibly: a step depends on it without performing it); state the login rule (a generic "Log in as..." setup step does not count for login or password changes; only steps that work the login page itself count); limit reasons to 25 words; require quotes copied word for word; require each step quote to be one step only.
- Timeout 50 seconds. No automatic retry. On error, timeout, or schema failure: message naming the cause, no partial results, no export, log `ai_response` with the status, exit 2.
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
2. A ticket quote must appear in the normalized ticket text. Each step quote must appear in the normalized steps of that same test. The test ID must exist in the library. An empty quote counts as not found.
3. If any check fails, the whole item goes to the removed list with its reason. Partly supported items are never kept.
4. Uncovered items need their ticket quote found; otherwise they are removed with reason `ticket quote not found`.
5. Duplicate test ID: keep the first, log the duplicate.
6. verified_step_count = number of distinct step quotes that passed.
7. Order within each group: verified_step_count descending, then test ID ascending.
8. If no test item survives: show "No affected tests found" and continue to review (uncovered items and the removed list are still shown).

## 7. Review (C5, FR-07, NFR-04, NFR-05)

- Order shown: likely, possibly, uncovered, then the removed list.
- Each item on consecutive lines, blank line between items: first line with test ID, title, group, action, automation file; then the reason, the ticket quote, and each step quote on its own line. Uncovered items: the same, with the ticket quote only.
- Commands: accept, reject, change action (update to retire or back), add `<test id>`, quit.
- An added test must exist in the library and must not already be in the main list; otherwise refuse and prompt again.
- Statuses: `suggested` to `accepted`, `accepted with changed action`, or `rejected`. Added tests start as `added by reviewer`. No other transitions.

## 8. Export (C6, FR-08, I3)

- Refuse to write while any item is `suggested`.
- Columns: `run_id, type, test_id, title, status, action, automation_file, reason, ticket_quote, step_quotes`. `type` is `test`, `added`, or `uncovered`. Step quotes joined with ` | `. Fields that do not apply are empty.
- Rows: accepted tests (with final action), added tests, accepted uncovered items. Never rejected items. The AI is not called.
- If the path cannot be written: ask for another path, keep all decisions.

## 9. Run log (C7, I4, NFR-10)

- File: same folder as the export, named `<export stem>.log.jsonl` (for `results/t01.csv`, the log is `results/t01.log.jsonl`). One JSON object per line, appended.
- Every line has `time` (ISO 8601), `run_id`, `event`.
- Events: `run_started` (model, prompt_version, ticket_file, library_file, test_count), `input_error` (reason), `ai_response` (status `ok` | `error` | `timeout` | `schema_error`, duration_s), `candidate` (test_id, group, action), `removed` (item_id, test_id, reason), `duplicate` (test_id), `decision` (item_id, status, final_action), `added` (test_id), `run_ended` (outcome `exported` | `failed` | `quit`, counts).
- `duplicate` is a small addition to the I4 list, for the Section 7.5 rule "logs the duplicate".
- Never log ticket text, test steps, quotes, reasons, or credentials.
- `run_ended` is written on every exit path once the log exists.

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
