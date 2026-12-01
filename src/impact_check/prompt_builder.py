"""C2: build the AI request from the versioned prompt, the ticket text, and each test's ID,
title and steps (SPEC Section 5). Nothing else goes in: never automation_file.
"""

from importlib import resources

from impact_check.models import TestCase, Ticket


def load_prompt(version: str) -> str:
    """I2: read the versioned prompt, impact_check/prompts/impact_prompt_<version>.md.

    The prompt ships inside the package as package data, so importlib.resources finds it
    in a regular install as well as in an editable one.
    """
    prompt = resources.files("impact_check") / "prompts" / f"impact_prompt_{version}.md"
    return prompt.read_text(encoding="utf-8")


def build_request(prompt: str, ticket: Ticket, tests: list[TestCase]) -> dict:
    """I2: return the request content: the prompt as the system text, and one user message
    holding the ticket text and, for each test, only its id, title and steps.
    """
    lines = ["<ticket>", ticket.text.strip(), "</ticket>", "", "<tests>"]
    for test in tests:
        # Only these three fields of a TestCase are sent. automation_file is never read here.
        lines += ["<test>", f"<id>{test.id}</id>", f"<title>{test.title}</title>", "<steps>", test.steps, "</steps>", "</test>"]
    lines.append("</tests>")
    return {"system": prompt, "messages": [{"role": "user", "content": "\n".join(lines)}]}
