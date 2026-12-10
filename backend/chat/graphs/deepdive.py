"""Deep Dive mode: the same kind of agent, told to reason before every tool call and to
check that the evidence is enough. The higher round limit lives in config.LIMITS.

shortcut: the sufficiency check is only in the prompt (v1). Add a separate check node (v2)
if evaluation shows the agent often answers too early.
"""
from langchain.agents import create_agent

from backend.chat.models import agent_middleware, language_middleware
from backend.chat.prompts import DEEPDIVE_PROMPT
from backend.chat.tools import ALL_TOOLS


def build_deepdive(model):
    return create_agent(model, tools=ALL_TOOLS, system_prompt=DEEPDIVE_PROMPT, name="deepdive", middleware=[language_middleware(), *agent_middleware(model)])
