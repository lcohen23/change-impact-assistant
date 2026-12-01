"""Run settings for the one AI request (SPEC Section 5).

MODEL and PROMPT_VERSION are written to the run log in run_started.
"""

MODEL = "claude-sonnet-5-5"
PROMPT_VERSION = "v1"  # the prompt is src/impact_check/prompts/impact_prompt_v1.md
TIMEOUT_SECONDS = 50  # SPEC 5: one request, no automatic retry
EFFORT = "medium"  # output_config.effort: thinking is always on for this model; effort sets its depth
MAX_TOKENS = 16000  # room for the model's thinking plus the JSON answer in one non-streaming request
