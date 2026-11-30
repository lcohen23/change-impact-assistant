# Answer key and scoring rules

Written by the student before the first AI run and kept fixed (risk R3). Any later change is recorded at the bottom with the date and reason.

## Files

- `affected_tests.csv`: for each ticket, the tests it affects, with `group` (likely or possibly) and `action` (update or retire). 14 rows. T03 has none on purpose (scenario S3).
- `uncovered_items.csv`: for each ticket, the behaviors no existing test covers. 45 rows. `in_ticket_text = no` marks the two T02 items that describe the real change hidden behind the vague ticket (scenario S2); the tool cannot quote those.

## Definitions used when writing the key

- **Likely:** a step performs or checks the changed behavior (FR-03).
- **Possibly:** a step depends on the changed behavior without performing it (FR-03).
- **Retire:** the test no longer makes sense after the change. Counted as likely.
- **Login rule:** a generic "Log in as..." setup step does not count for login or password tickets. Only a step that works the login page itself (enters credentials, clicks Log in, checks a login message or page) counts. The AI prompt uses the same rule.
- **T02 rule:** the visual cleanup (spacing, fonts, CSS) changes no text or behavior, so it affects a test only if a step checks the page's general appearance.
- **Uncovered:** a ticket behavior that would need a brand-new test. A behavior is covered if a test already checks it, or if a test marked likely would check it once updated. Headings and purpose lines are not behaviors.
- Each ticket is judged on its own, as if it were the only change shipped.

## How runs are scored

1. One run = one ticket against `data/test_library.csv`. Each ticket runs twice (R4). Headline numbers use the first run; the second run is reported to show repeatability.
2. **Found test:** a key test whose ID appears in the tool's main list (likely or possibly) after the quote check. Items in the removed list do not count as found.
3. **Recall (FR-03):** found key tests / all key tests. **Precision (FR-03):** listed tests that are in the key / all listed tests. Both are pooled over the 10 tickets (counts summed), and also shown per ticket. T03 has no key tests, so it counts only toward precision and the "No affected tests found" check.
4. **Group agreement (FR-03):** among found tests, the share whose group matches the key. Reported with no pass mark. Action agreement is reported the same way.
5. **Uncovered found (FR-06):** a key item counts as found if any uncovered item the tool returns has a ticket quote that, after collapsing whitespace and standardizing quotation marks, contains the key sentence, is contained in it, or shares at least 5 consecutive words with it. Pooled over all 45 items, and also shown without the two hidden T02 items.
6. **Targets** (A2 report): recall at least 80%, precision at least 60%, uncovered found at least 80%.
7. With 14 key tests, each missed test moves recall by about 7 points, and several tickets have one or two key tests. Per-ticket percentages are reported as counts as well.

## Changes after the first run

None yet.
