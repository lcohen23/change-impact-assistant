# CLAUDE.md

Working rules for Claude Code in this repository.

## What this project is

`impact-check` is a Python command-line tool. It reads a change ticket (.txt) and a test library export (.csv), makes one call to the Claude API, checks every quote in the answer against the source files, lets a QA engineer review the results in the terminal, and writes a CSV export plus a JSON Lines run log. It is a course prototype (CEN 4010 Final Project) built from a written design.

**The design is fixed in `docs/SPEC.md`. Read it before any work.** Do not add features, components, or dependencies that the spec does not call for. If the spec is unclear or seems wrong, stop and ask instead of guessing.

## How we work

- Build **one stage at a time**, only the stage you are asked for (SPEC Section 10). Do not start the next stage.
- At the end of a stage: run `pytest`, then report (1) what you built, (2) which test proves which requirement ID, (3) anything you were unsure about. Then stop and wait.
- **Do not commit or push.** The student reviews and commits every change.
- Keep the code small and plain: standard library first. Allowed dependencies: `anthropic` (from Stage 3), `pytest` (dev). Ask before adding anything else.
- Put the requirement ID in the docstring of each function that enforces one (for example `"""FR-02: reject repeated test IDs."""`).
- Code that enforces NFR-03 (quote check), FR-08 (export gate), and NFR-08 (file writing) is reviewed line by line by the student: keep it short, direct, and commented where a rule applies.

## Never

- Never edit anything in `data/` (`test_library.csv`, `tickets/`, `answer_key/`). These are fixed inputs and the hand-written answer key.
- Never read `data/answer_key/` from the tool's code. Only the Stage 6 scoring script may read it.
- Never put a real API key, a token, or real company data anywhere in the repo. The key comes only from `IMPACT_API_KEY`. `.env` stays out of git; `.env.example` shows the variable name only.
- Never make network calls in tests. Use saved fixtures and mocks.
- Never send `automation_file` to the AI, and never log ticket text, steps, quotes, or reasons.

## Layout

```
src/impact_check/      models.py, run_record.py (C7), cli.py (C1), prompt_builder.py (C2),
                       ai_client.py (C3), evidence.py (C4), review.py (C5), export.py (C6), config.py
src/impact_check/prompts/  versioned prompt files (package data), e.g. impact_prompt_v1.md
tests/                 pytest tests; tests/fixtures/ for small sample files and saved AI responses
data/                  test_library.csv, tickets/T01.txt to T10.txt, answer_key/ (do not edit)
docs/SPEC.md           the build specification
```

- Python 3.10 or newer. Use `pathlib` for paths and UTF-8 for all file reads and writes.
- `pyproject.toml` defines the `impact-check` entry point (`impact_check.cli:main`).
- Run tests with `pytest` from the repo root.
