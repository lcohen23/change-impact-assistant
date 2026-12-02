# Contributing

`impact-check` is a course prototype (CEN 4010 Final Project) built from a fixed design in [docs/SPEC.md](docs/SPEC.md). Read the spec before you change anything.

## Setup

You need Python 3.10 or newer.

Windows (PowerShell):

```
py -3 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

macOS or Linux:

```
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

Running the tool itself needs an API key in the `IMPACT_API_KEY` environment variable (`.env.example` shows the name), and each run makes one paid API call. The tests need neither.

## Running tests

From the repository root:

```
pytest
```

The tests use a fake Anthropic client and the small files in `tests/fixtures/`, so they need no API key and no network. `tests/conftest.py` blocks the network and fails any test that tries to use it. CI runs the tests on every push to `main` and every pull request (Ubuntu and Windows, Python 3.10 and 3.14).

## Rules

- **Spec first.** Don't add features, components or dependencies that `docs/SPEC.md` doesn't call for. If the spec is unclear or seems wrong, ask before writing code. The only dependencies are `anthropic` and, for development, `pytest`.
- **Update SPEC Section 11 when behavior changes.** Add one line saying what changed and why.
- **One change per pull request.**
- **Never edit `data/`.** `test_library.csv`, `tickets/` and `answer_key/` are fixed inputs and the hand-written answer key. The tool's code never reads `answer_key/`; only the Stage 6 scoring script may.
- **No real data.** Tickets, tests and fixtures are synthetic. Never add real company data, and never log ticket text, test steps, quotes or reasons.
- **No keys.** Never commit an API key or token. The key comes only from `IMPACT_API_KEY`, and `.env` stays out of git.
- **No network in tests.** Use saved fixtures and the fake client.
