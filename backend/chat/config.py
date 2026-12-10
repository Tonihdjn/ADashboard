"""Limits and policies for the chatbot. Env overrides keep tuning out of the code."""
import os

# recursion_limit counts graph steps, not tool calls: one tool round is about 2 steps.
LIMITS = {"standard": 12, "deepdive": 35, "multitask": 60}
SPECIALIST_LIMIT = int(os.getenv("CHAT_SPECIALIST_LIMIT") or 14)
MAX_REVISIONS = int(os.getenv("CHAT_MAX_REVISIONS") or 2)  # verifier-triggered reruns
MAX_STEPS = 5
MAX_TOOL_CHARS = 6000  # tool output is cut before it reaches the model
PLANNER_HISTORY = 8  # earlier chat messages the planner sees

# "always": every plan needs approval. "multi_step_only": a one-step plan runs directly
# (every specialist is read-only; switch to "always" once one can write or touch sensitive data).
APPROVAL_POLICY = os.getenv("CHAT_APPROVAL_POLICY") or "multi_step_only"

MODES = ("standard", "deepdive", "multitask")
