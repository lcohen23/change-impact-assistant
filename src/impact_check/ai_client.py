"""C3: send the one AI request (SPEC Section 5). The only module that uses the network.

The key comes only from IMPACT_API_KEY and is never printed or logged (NFR-02).
"""

import os
import time
from dataclasses import dataclass

import anthropic

from impact_check import config
from impact_check.models import ACTIONS, GROUPS

API_KEY_VARIABLE = "IMPACT_API_KEY"

# The SPEC Section 5 response schema, sent as structured output. C4 still checks every
# response by hand, so nothing depends on the API enforcing it.
RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "affected_tests": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "test_id": {"type": "string"},
                    "group": {"type": "string", "enum": list(GROUPS)},
                    "action": {"type": "string", "enum": list(ACTIONS)},
                    "reason": {"type": "string"},
                    "ticket_quote": {"type": "string"},
                    "step_quotes": {"type": "array", "items": {"type": "string"}, "minItems": 1},
                },
                "required": ["test_id", "group", "action", "reason", "ticket_quote", "step_quotes"],
                "additionalProperties": False,
            },
        },
        "uncovered": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"ticket_quote": {"type": "string"}},
                "required": ["ticket_quote"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["affected_tests", "uncovered"],
    "additionalProperties": False,
}


class MissingCredentialError(Exception):
    """NFR-02: IMPACT_API_KEY is not set. Nothing was sent."""


@dataclass
class AIReply:
    """What C3 returns. status is "ok" (text holds the raw response), "error" or "timeout"
    (message names the cause). duration_s is how long the request took.
    """

    status: str
    duration_s: float
    text: str = ""
    message: str = ""


def read_api_key() -> str:
    """NFR-02: read the key from IMPACT_API_KEY only. A missing or blank key raises MissingCredentialError."""
    key = os.environ.get(API_KEY_VARIABLE, "").strip()
    if not key:
        raise MissingCredentialError(f"{API_KEY_VARIABLE} is not set")
    return key


def _seconds_since(start: float) -> float:
    return round(time.monotonic() - start, 2)


def _hide(key: str, message: str) -> str:
    """NFR-02: make sure the key can never appear in a message, whatever the error text holds."""
    return message.replace(key, "[hidden]")


def send(request: dict) -> AIReply:
    """I2, NFR-09: send one request (from C2) with a 50-second timeout and no automatic retry,
    and measure how long it takes. The key is read first, so a missing key sends nothing.
    """
    key = read_api_key()
    client = anthropic.Anthropic(api_key=key, timeout=config.TIMEOUT_SECONDS, max_retries=0)  # NFR-09: no retry
    # NFR-07: one named model. No refusal fallback, which would let another model answer.
    start = time.monotonic()
    try:
        response = client.messages.create(
            model=config.MODEL,
            max_tokens=config.MAX_TOKENS,
            output_config={"effort": config.EFFORT, "format": {"type": "json_schema", "schema": RESPONSE_SCHEMA}},
            **request,  # system and messages from C2
        )
    except anthropic.APITimeoutError:
        return AIReply("timeout", _seconds_since(start), message=f"no answer within {config.TIMEOUT_SECONDS} seconds")
    except anthropic.APIStatusError as error:
        cause = f"HTTP {error.status_code}: {error.api_message or error}"
        return AIReply("error", _seconds_since(start), message=_hide(key, cause))
    except anthropic.APIConnectionError as error:
        return AIReply("error", _seconds_since(start), message=_hide(key, f"could not reach the AI service: {error}"))
    except anthropic.APIError as error:
        return AIReply("error", _seconds_since(start), message=_hide(key, f"unusable reply from the AI service: {error}"))
    duration = _seconds_since(start)

    # A cut-off or declined answer is reported by its cause, not as a schema failure.
    if response.stop_reason in ("max_tokens", "refusal"):
        return AIReply("error", duration, message=f"the AI stopped before finishing (stop_reason: {response.stop_reason})")
    # Thinking blocks come first; the JSON answer is in the text block.
    text = "".join(block.text for block in response.content if block.type == "text")
    return AIReply("ok", duration, text=text)
