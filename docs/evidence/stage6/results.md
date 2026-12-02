# Stage 6 validation results

Written by `scripts/score_validation.py` from the runs in `docs/evidence/stage6/` and the answer key in `data/answer_key/`, following `data/answer_key/SCORING.md` ("How runs are scored"). Every run accepted every item, so each export holds every item that passed the quote check. Headline numbers are run1; run2 shows repeatability (R4). Results are reported as they came out.

## Summary

| Measure | Target | run1 (headline) | run2 |
|---|---|---|---|
| Recall (FR-03) | ≥ 80% | 12/14 (86%) | 12/14 (86%) |
| Precision (FR-03) | ≥ 60% | 12/26 (46%) | 12/28 (43%) |
| Uncovered found, all key items (FR-06) | ≥ 80% | 11/45 (24%) | 12/45 (27%) |
| Uncovered found, without the hidden T02 items | - | 11/43 (26%) | 12/43 (28%) |
| Group agreement (found tests) | no pass mark | 6/12 (50%) | 6/12 (50%) |
| Action agreement (found tests) | no pass mark | 10/12 (83%) | 10/12 (83%) |
| Exported quotes that pass the recheck (NFR-03) | 100% | 61/61 (100%) | 66/66 (100%) |
| Reasons over 25 words (NFR-05) | 0 | 1 of 26 (longest 30) | 2 of 28 (longest 26) |
| Slowest time to first review prompt, s (NFR-06) | ≤ 60 | 13.54 | 12.82 |
| Slowest AI response duration_s | - | 9.82 | 8.65 |
| T03 shows "No affected tests found" (S3) | yes | yes | yes |
| Runs that exported (exit 0) | 10 | 10 | 10 |

## Affected tests per ticket (run1)

| Ticket | Key tests | Listed | Found | Missed | Listed, not in key | Recall | Precision | Group agrees | Action agrees |
|---|---|---|---|---|---|---|---|---|---|
| T01 | 2 | 8 | TC-01, TC-04 | - | TC-03, TC-08, TC-11, TC-15, TC-41, TC-43 | 2/2 (100%) | 2/8 (25%) | 1/2 (50%) | 2/2 (100%) |
| T02 | 2 | 1 | TC-14 | TC-39 | - | 1/2 (50%) | 1/1 (100%) | 1/1 (100%) | 1/1 (100%) |
| T03 | 0 | 0 | - | - | - | n/a | n/a | n/a | n/a |
| T04 | 2 | 4 | TC-11, TC-41 | - | TC-01, TC-04 | 2/2 (100%) | 2/4 (50%) | 0/2 (0%) | 2/2 (100%) |
| T05 | 1 | 3 | TC-26 | - | TC-23, TC-33 | 1/1 (100%) | 1/3 (33%) | 1/1 (100%) | 0/1 (0%) |
| T06 | 2 | 3 | TC-20, TC-44 | - | TC-18 | 2/2 (100%) | 2/3 (67%) | 2/2 (100%) | 2/2 (100%) |
| T07 | 1 | 2 | TC-39 | - | TC-13 | 1/1 (100%) | 1/2 (50%) | 1/1 (100%) | 0/1 (0%) |
| T08 | 1 | 2 | - | TC-22 | TC-41, TC-42 | 0/1 (0%) | 0/2 (0%) | n/a | n/a |
| T09 | 1 | 1 | TC-48 | - | - | 1/1 (100%) | 1/1 (100%) | 0/1 (0%) | 1/1 (100%) |
| T10 | 2 | 2 | TC-31, TC-34 | - | - | 2/2 (100%) | 2/2 (100%) | 0/2 (0%) | 2/2 (100%) |
| **All** | 14 | 26 | 12 | 2 | 14 | 12/14 (86%) | 12/26 (46%) | 6/12 (50%) | 10/12 (83%) |

## Affected tests per ticket (run2)

| Ticket | Key tests | Listed | Found | Missed | Listed, not in key | Recall | Precision | Group agrees | Action agrees |
|---|---|---|---|---|---|---|---|---|---|
| T01 | 2 | 8 | TC-01, TC-04 | - | TC-02, TC-08, TC-11, TC-15, TC-41, TC-43 | 2/2 (100%) | 2/8 (25%) | 1/2 (50%) | 2/2 (100%) |
| T02 | 2 | 1 | TC-14 | TC-39 | - | 1/2 (50%) | 1/1 (100%) | 1/1 (100%) | 1/1 (100%) |
| T03 | 0 | 0 | - | - | - | n/a | n/a | n/a | n/a |
| T04 | 2 | 3 | TC-11, TC-41 | - | TC-01 | 2/2 (100%) | 2/3 (67%) | 0/2 (0%) | 2/2 (100%) |
| T05 | 1 | 3 | TC-26 | - | TC-23, TC-33 | 1/1 (100%) | 1/3 (33%) | 1/1 (100%) | 0/1 (0%) |
| T06 | 2 | 4 | TC-20, TC-44 | - | TC-15, TC-18 | 2/2 (100%) | 2/4 (50%) | 2/2 (100%) | 2/2 (100%) |
| T07 | 1 | 2 | TC-39 | - | TC-13 | 1/1 (100%) | 1/2 (50%) | 1/1 (100%) | 0/1 (0%) |
| T08 | 1 | 4 | - | TC-22 | TC-24, TC-30, TC-41, TC-42 | 0/1 (0%) | 0/4 (0%) | n/a | n/a |
| T09 | 1 | 1 | TC-48 | - | - | 1/1 (100%) | 1/1 (100%) | 0/1 (0%) | 1/1 (100%) |
| T10 | 2 | 2 | TC-31, TC-34 | - | - | 2/2 (100%) | 2/2 (100%) | 0/2 (0%) | 2/2 (100%) |
| **All** | 14 | 28 | 12 | 2 | 16 | 12/14 (86%) | 12/28 (43%) | 6/12 (50%) | 10/12 (83%) |

## Uncovered items (FR-06)

A key item is found if an exported uncovered quote for its ticket contains it, is contained in it, or shares at least 5 consecutive words with it (after normalizing). Hidden items (`in_ticket_text = no`) cannot be quoted.

| Item | Hidden | run1 | run2 |
|---|---|---|---|
| T01-U1 |  | **not found** | **not found** |
| T01-U2 |  | **not found** | **not found** |
| T01-U3 |  | **not found** | **not found** |
| T01-U4 |  | **not found** | **not found** |
| T01-U5 |  | contains | contains |
| T01-U6 |  | contains | contains |
| T01-U7 |  | contains | contains |
| T01-U8 |  | **not found** | **not found** |
| T01-U9 |  | **not found** | contains |
| T01-U10 |  | **not found** | **not found** |
| T01-U11 |  | **not found** | **not found** |
| T02-U1 | yes | **not found** | **not found** |
| T02-U2 | yes | **not found** | **not found** |
| T03-U1 |  | **not found** | **not found** |
| T03-U2 |  | contains | contains |
| T03-U3 |  | contains | contains |
| T04-U1 |  | **not found** | **not found** |
| T04-U2 |  | **not found** | **not found** |
| T04-U3 |  | **not found** | **not found** |
| T04-U4 |  | **not found** | **not found** |
| T04-U5 |  | **not found** | **not found** |
| T04-U6 |  | contained | contained |
| T04-U7 |  | **not found** | **not found** |
| T05-U1 |  | **not found** | **not found** |
| T05-U2 |  | **not found** | **not found** |
| T05-U3 |  | contains | contains |
| T05-U4 |  | contains | contains |
| T05-U5 |  | **not found** | **not found** |
| T05-U6 |  | **not found** | **not found** |
| T05-U7 |  | **not found** | **not found** |
| T06-U1 |  | **not found** | **not found** |
| T06-U2 |  | **not found** | **not found** |
| T06-U3 |  | **not found** | **not found** |
| T07-U1 |  | **not found** | **not found** |
| T07-U2 |  | **not found** | **not found** |
| T08-U1 |  | **not found** | **not found** |
| T08-U2 |  | contains | contains |
| T08-U3 |  | **not found** | **not found** |
| T08-U4 |  | **not found** | **not found** |
| T09-U1 |  | **not found** | **not found** |
| T09-U2 |  | **not found** | **not found** |
| T09-U3 |  | contains | contains |
| T09-U4 |  | contains | contains |
| T10-U1 |  | **not found** | **not found** |
| T10-U2 |  | **not found** | **not found** |

run1: 9 uncovered items exported; 0 match no key item.

run2: 10 uncovered items exported; 0 match no key item.

## Timing (NFR-06)

`duration_s` is the AI request time from the run log. Time to first review prompt is wall time from process start until the first review prompt appeared, measured by `scripts/run_validation.py`.

| Ticket | run1 exit | run1 duration_s | run1 first prompt s | run2 exit | run2 duration_s | run2 first prompt s |
|---|---|---|---|---|---|---|
| T01 | 0 | 6.76 | 10.87 | 0 | 6.20 | 9.87 |
| T02 | 0 | 1.95 | 6.22 | 0 | 2.13 | 5.93 |
| T03 | 0 | 1.81 | 5.69 | 0 | 1.84 | 5.54 |
| T04 | 0 | 9.82 | 13.54 | 0 | 8.65 | 12.82 |
| T05 | 0 | 5.32 | 9.02 | 0 | 3.85 | 8.03 |
| T06 | 0 | 3.31 | 7.19 | 0 | 3.99 | 8.27 |
| T07 | 0 | 2.75 | 6.42 | 0 | 2.84 | 6.63 |
| T08 | 0 | 2.90 | 6.67 | 0 | 4.32 | 8.05 |
| T09 | 0 | 3.30 | 7.23 | 0 | 2.66 | 6.47 |
| T10 | 0 | 2.97 | 6.75 | 0 | 3.01 | 6.53 |
| **Max** |  | 9.82 | 13.54 |  | 8.65 | 12.82 |
| **Median** |  | 3.13 | 6.97 |  | 3.43 | 7.33 |

## Repeatability (R4)

| Ticket | run1 tests | run2 tests | Differ | Same test, other group or action |
|---|---|---|---|---|
| T01 | TC-01, TC-03, TC-04, TC-08, TC-11, TC-15, TC-41, TC-43 | TC-01, TC-02, TC-04, TC-08, TC-11, TC-15, TC-41, TC-43 | 2 | - |
| T02 | TC-14 | TC-14 | 0 | - |
| T03 | - | - | 0 | - |
| T04 | TC-01, TC-04, TC-11, TC-41 | TC-01, TC-11, TC-41 | 1 | - |
| T05 | TC-23, TC-26, TC-33 | TC-23, TC-26, TC-33 | 0 | - |
| T06 | TC-18, TC-20, TC-44 | TC-15, TC-18, TC-20, TC-44 | 1 | TC-18 |
| T07 | TC-13, TC-39 | TC-13, TC-39 | 0 | - |
| T08 | TC-41, TC-42 | TC-24, TC-30, TC-41, TC-42 | 2 | - |
| T09 | TC-48 | TC-48 | 0 | - |
| T10 | TC-31, TC-34 | TC-31, TC-34 | 0 | - |

## Removed items and duplicates

None in either round.

## Quote recheck (NFR-03) and reason length (NFR-05)

- run1: 61 of 61 exported quotes found again in the ticket or in one step of their test. Failures: none.
- run1: 1 of 26 reasons over 25 words: T05 TC-26 (30 words).
- run2: 66 of 66 exported quotes found again in the ticket or in one step of their test. Failures: none.
- run2: 2 of 28 reasons over 25 words: T04 TC-01 (26 words), T04 TC-11 (26 words).

## Scenarios

- **S1 (normal ticket, T01), run1:** exit code 0, export written: yes.
  - Tests listed: TC-01 (likely, update), TC-04 (likely, retire), TC-11 (likely, update), TC-41 (likely, update), TC-03 (possibly, update), TC-08 (possibly, update), TC-15 (possibly, update), TC-43 (possibly, update).
  - "Remember me" test TC-04 (Remember me keeps the user logged in) listed with action retire: yes (listed with action retire).
  - SMS or authenticator app choice listed as uncovered: no. The ticket has 2 sentences naming SMS and an authenticator app, checked by the SCORING.md rule 5 match: "Users choose one of two methods: a code sent by SMS, or a code from an authenticator app.": no exported uncovered quote matches; "A setup window walks the user through choosing SMS or an authenticator app.": no exported uncovered quote matches.
  - Validation runs accept every item by script, so the human review part of S1 is shown in the demo, not here.
- **S2 (vague ticket, T02):** run1 found 1 of the 2 key tests (TC-14, TC-39): TC-14. The 2 hidden uncovered items cannot be quoted, so they count as not found.
- **S3 (no affected tests, T03):** "No affected tests found" shown: run1 yes, run2 yes. Tests listed: run1 -, run2 -.
- **S4 (invalid key, T01):** exit code 2, ai_response error, run_ended failed, export written: no. As expected.

## Scoring notes

- **5 consecutive words (SCORING.md rule 5):** both texts are normalized and split into words at spaces. Punctuation around a word is ignored, so "(2FA)" and "2FA" are the same word, and letter case is kept. A match needs the same 5 words in the same order in both texts. No key item in either round was found by this rule alone; every match was "contains" or "contained".
- **Short quotes count:** a quote contained in a key sentence counts, whatever its length. In run1, found only this way: T04-U6, through "new team sign-up" (3 words) and "resetting a password" (3 words). Without it, run1 uncovered found would be 10/45 (22%), or 10/43 (23%) without the hidden T02 items.
- **One quote can match several key items:** a quote that contains several key sentences finds each of them. In run1: T01, one 37-word quote: T01-U5, T01-U6, T01-U7; T03, one 31-word quote: T03-U2, T03-U3.
- **NFR-06 times include start-up:** time to first review prompt is measured from process start, so it includes about 4 s of Python and SDK start-up before the AI request; in these runs, the time outside the AI request (first prompt minus duration_s) was 3.52 to 4.28 s.
- **S4 transcript order:** the S4 transcript shows the error line before "Loaded T01.txt" because the tool's output was read through a pipe, where the error (stderr) is written at once and the stdout line waits in a buffer until the process exits; a terminal shows the normal order.
