"""Standard mode: one agent, three tools. Cheap and fast."""
from langchain.agents import create_agent

from backend.chat.models import agent_middleware, language_middleware
from backend.chat.prompts import STANDARD_PROMPT
from backend.chat.tools import ALL_TOOLS


def build_standard(model):
    return create_agent(model, tools=ALL_TOOLS, system_prompt=STANDARD_PROMPT, name="standard", middleware=[language_middleware(), *agent_middleware(model)])
