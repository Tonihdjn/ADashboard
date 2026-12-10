"""Root graph: routes each turn to one mode. ``messages`` is shared, so the user can switch
mode in the middle of a conversation; the checkpointer lives here and subgraphs inherit it."""
from __future__ import annotations

from typing import Annotated, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages

from backend.chat.graphs.deepdive import build_deepdive
from backend.chat.graphs.multitask import build_multitask
from backend.chat.graphs.standard import build_standard


class RootState(TypedDict):
    mode: Literal["standard", "deepdive", "multitask"]
    messages: Annotated[list, add_messages]


def route_mode(state: RootState) -> str:
    return state["mode"]


def build_root(model, checkpointer, by_mode: dict | None = None):
    """``by_mode`` optionally gives a different chat model to each mode; ``model`` is the default."""
    by_mode = by_mode or {}
    root = StateGraph(RootState)
    root.add_node("standard", build_standard(by_mode.get("standard", model)))
    root.add_node("deepdive", build_deepdive(by_mode.get("deepdive", model)))
    root.add_node("multitask", build_multitask(by_mode.get("multitask", model), worker=by_mode.get("worker")))
    root.add_conditional_edges(
        START, route_mode, {"standard": "standard", "deepdive": "deepdive", "multitask": "multitask"}
    )
    for name in ("standard", "deepdive", "multitask"):
        root.add_edge(name, END)
    return root.compile(checkpointer=checkpointer)
