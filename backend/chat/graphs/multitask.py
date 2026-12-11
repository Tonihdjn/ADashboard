"""Multi Task mode: plan -> (user approval) -> specialists in parallel waves -> synthesize ->
verify -> (rerun flagged steps) -> answer.

Rules that keep interrupt() safe (LangGraph re-runs a node from its start on resume):
the approval node holds only the interrupt and routing, with no LLM call or side effect
before it, and is never wrapped in try/except. Auto-approval is decided by a conditional edge
before the node, not by skipping interrupt() inside it.
"""
from __future__ import annotations

import json
from typing import Annotated, Literal, TypedDict

from langchain.agents import create_agent
from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.types import Command, Send, interrupt

from backend import rag
from backend.chat import config as cfg
from backend.chat import prompts
from backend.chat.models import agent_middleware, answer_language, with_fallback
from backend.chat.schemas import Plan, SpecialistOutput, Verdict
from backend.chat.tools import TOOLS

SPECIALISTS = ("bi", "sop", "db")
PROMPTS = {"bi": prompts.BI_PROMPT, "sop": prompts.SOP_PROMPT, "db": prompts.DB_PROMPT}
ACCESS = {
    "bi": "active dataset (Gen BI)",
    "sop": "SOP documents (RAG)",
    "db": "gold tables: receipts, products, customers, targets (read-only)",
}
RESET = {"__reset__": True}


def add_results(old: list | None, new: list) -> list:
    """Reducer: append results; [RESET] clears them at the start of each turn, because the
    plain ``operator.add`` would carry the previous question's results into the next one."""
    if new == [RESET]:
        return []
    return (old or []) + new


class MultiTaskState(TypedDict, total=False):
    messages: Annotated[list[AnyMessage], add_messages]
    feedback: str | None  # revision note from the user
    plan: dict  # Plan.model_dump() plus status, data_access, estimated_cost
    round: int  # 0 = first execution, +1 per verifier-triggered rerun
    target_ids: list[int]  # steps to run in this round
    results: Annotated[list[dict], add_results]
    draft: str
    verdict: dict


def text_of(message) -> str:
    """Visible text of a message. Content can be a string or a list of parts: plain strings
    (Gemini/Gemma), {"type": "text"} blocks, and "thinking"/"reasoning" blocks, which are skipped."""
    content = message.content
    if isinstance(content, str):
        return content
    parts = []
    for part in content or []:
        if isinstance(part, str):
            parts.append(part)
        elif isinstance(part, dict) and part.get("type", "text") == "text":
            parts.append(str(part.get("text", "")))
    return "".join(parts)



def last_question(state: MultiTaskState) -> str:
    for message in reversed(state["messages"]):
        if message.type == "human":
            return text_of(message)
    return ""


def latest_results(state: MultiTaskState) -> list[dict]:
    """Newest result per step (a rerun replaces the earlier one), in plan order."""
    by_step = {r["step_id"]: r for r in state["results"]}
    return [by_step[s["id"]] for s in state["plan"]["steps"] if s["id"] in by_step]


def material(results: list[dict]) -> str:
    return "\n\n".join(
        f"[Step {r['step_id']} | {r['specialist']} | {r['status']}]\n{r['answer'] or r.get('error', '(failed)')}"
        for r in results
    )


# --- Planning ----------------------------------------------------------------------------
def clean_steps(steps: list[dict]) -> list[dict]:
    """Renumber 1..n and keep only dependencies on earlier steps, so a plan cannot cycle."""
    position = {s["id"]: i for i, s in enumerate(steps, start=1)}
    out = []
    for i, step in enumerate(steps, start=1):
        deps = sorted({position[d] for d in step.get("depends_on", []) if d in position and position[d] < i})
        out.append(
            {
                "id": i,
                "specialist": step["specialist"],
                "task": step["task"][:500],
                "depends_on": deps,
                "data_access": [ACCESS[step["specialist"]]],
            }
        )
    return out


def planner_messages(state: MultiTaskState) -> list:
    history = [
        m
        for m in state["messages"]
        if m.type in ("human", "ai") and not getattr(m, "tool_calls", None) and text_of(m)
    ][-cfg.PLANNER_HISTORY :]
    msgs: list = [SystemMessage(prompts.PLANNER_PROMPT), *history]
    if state.get("feedback"):
        previous = [{"specialist": s["specialist"], "task": s["task"]} for s in state["plan"]["steps"]]
        msgs.append(
            HumanMessage(f"REVISION NOTE: {state['feedback']}\nPREVIOUS PLAN: {json.dumps(previous, ensure_ascii=False)}")
        )
    return msgs


def with_version(old: dict, new: dict) -> dict:
    """``new`` carrying ``old`` (and its earlier versions) in ``versions``, but only if the steps changed."""
    def key(p):
        return [(s["specialist"], s["task"], s["depends_on"]) for s in p["steps"]]

    earlier = old.get("versions", [])
    if key(old) == key(new):
        return {**new, "versions": earlier}
    return {**new, "versions": [*earlier, {"goal": old["goal"], "steps": old["steps"]}]}


def make_planner(model):
    structured = with_fallback(model, Plan)

    def planner(state: MultiTaskState):
        question = last_question(state)
        try:
            plan = structured.invoke(planner_messages(state))
            steps, goal, language = clean_steps([s.model_dump() for s in plan.steps]), plan.goal[:300], plan.language.strip()[:30] or answer_language(question)
        except Exception:  # noqa: BLE001 - fall back to one step for the whole question
            kind = "sop" if rag.is_sop_question(question, rag.search(question)) else "bi"
            steps, goal, language = clean_steps([{"id": 1, "specialist": kind, "task": question}]), question[:300], answer_language(question)
        plan = {
            "goal": goal,
            "language": language,
            "steps": steps,
            "estimated_cost": f"about {len(steps) + 2} LLM calls",
            "status": "pending_approval",
        }
        if state.get("feedback") and state.get("plan"):  # a revision of this turn's plan, not a new question
            plan = with_version(state["plan"], plan)
        return {"plan": plan, "feedback": None}  # clear the note so the next turn does not reuse it

    return planner


def requires_approval(plan: dict) -> bool:
    return cfg.APPROVAL_POLICY == "always" or len(plan["steps"]) > 1


def route_after_plan(state: MultiTaskState) -> Literal["approval", "start_round"]:
    return "approval" if requires_approval(state["plan"]) else "start_round"


# --- Approval (interrupt only) -------------------------------------------------------------
def approval(state: MultiTaskState) -> Command[Literal["start_round", "planner", "__end__"]]:
    decision = interrupt({"type": "plan_approval", "plan": state["plan"]})
    action = decision.get("action")
    if action == "approve":
        steps = decision.get("steps")
        if not steps:
            return Command(goto="start_round")
        # The user edited the plan: renumber and re-check it like a planner plan (a pure transform,
        # safe to re-run when the node restarts after the interrupt).
        edited = clean_steps(steps)
        plan = with_version(state["plan"], {**state["plan"], "steps": edited, "estimated_cost": f"about {len(edited) + 2} LLM calls"})
        return Command(goto="start_round", update={"plan": plan})
    if action == "revise":
        return Command(goto="planner", update={"feedback": str(decision.get("notes", ""))[:1000]})
    rejected = {**state["plan"], "status": "rejected"}
    note = AIMessage("Plan rejected. No specialist was called.", additional_kwargs={"plan": rejected})
    return Command(goto=END, update={"plan": rejected, "messages": [note]})


# --- Execution in waves ----------------------------------------------------------------------
def start_round(state: MultiTaskState):
    ids = [s["id"] for s in state["plan"]["steps"]]
    return {"plan": {**state["plan"], "status": "approved"}, "round": 0, "target_ids": ids, "results": [RESET]}


def next_wave(state: MultiTaskState):
    """Send every step that is ready (its dependencies are done); synthesize when none is left."""
    if state["plan"]["status"] != "approved":  # checked in code, not only in the prompt
        raise RuntimeError("The plan has not been approved.")
    rnd, targets = state["round"], set(state["target_ids"])
    done = {r["step_id"] for r in state["results"] if r["round"] == rnd}
    latest = {r["step_id"]: r for r in state["results"]}
    ready = [
        s
        for s in state["plan"]["steps"]
        if s["id"] in targets
        and s["id"] not in done
        and all((d in done) or (d not in targets and d in latest) for d in s["depends_on"])
    ]
    if not ready:
        return "synthesizer"
    return [
        Send(s["specialist"], {"step": s, "round": rnd, "language": state["plan"].get("language") or answer_language(last_question(state)), "context": {d: latest[d] for d in s["depends_on"] if d in latest}})
        for s in ready
    ]


def format_context(context: dict) -> str:
    if not context:
        return ""
    lines = [f"Result of step {d}: {r['answer'][:800]}" for d, r in sorted(context.items())]
    return "\n\nContext from earlier steps:\n" + "\n".join(lines)


def artifacts_of(messages) -> list[dict]:
    return [m.artifact for m in messages if m.type == "tool" and getattr(m, "artifact", None)]


def make_specialist(name: str, agent, fallback=None):
    def node(payload: dict) -> dict:  # payload comes from Send, not the whole state
        step = payload["step"]
        prompt = step["task"] + format_context(payload["context"])
        if payload.get("language"):  # specialists never see the chat, so tell them which language to answer in
            prompt += f"\n\nWrite your whole answer in {payload['language']} (the language of the user question), whatever language the data or tools use."
        request = {"messages": [{"role": "user", "content": prompt}]}
        try:
            try:
                out = agent.invoke(request, {"recursion_limit": cfg.SPECIALIST_LIMIT})
            except Exception:
                if fallback is None:
                    raise
                out = fallback.invoke(request, {"recursion_limit": cfg.SPECIALIST_LIMIT})
            used_tool = lambda o: any(m.type == "tool" and m.name == TOOLS[name].name for m in o["messages"])  # noqa: E731
            if not used_tool(out):
                # The model wrote its report without calling the tool once: ask again, then give up.
                nudge = {"role": "user", "content": "You have not called your tool yet. Call it now, then report what it returned."}
                out = agent.invoke({"messages": [*request["messages"], nudge]}, {"recursion_limit": cfg.SPECIALIST_LIMIT})
                if not used_tool(out):
                    raise RuntimeError("The specialist answered without using its tool.")
            structured = out.get("structured_response")
            if structured is not None:
                res = structured.model_dump()
            else:  # model ignored the output format: keep its text rather than lose the work
                res = {"answer": text_of(out["messages"][-1]), "sources": [], "confidence": 0.3, "status": "partial"}
            res["artifacts"] = artifacts_of(out["messages"])
            from backend.chat.events import build_steps  # late import: events imports this module

            res["steps"] = build_steps(out["messages"])
        except Exception as exc:  # noqa: BLE001 - a failed specialist is not a failed graph
            res = {"answer": "", "sources": [], "confidence": 0.0, "status": "failed", "artifacts": [], "error": str(exc)[:300]}
        return {"results": [{**res, "step_id": step["id"], "specialist": name, "round": payload["round"]}]}

    return node


# --- Synthesis, verification, revision ---------------------------------------------------------
def make_synthesizer(model):
    def synthesizer(state: MultiTaskState):
        results = latest_results(state)
        if not any(r["status"] != "failed" for r in results):
            return {"draft": "No specialist could answer.\n\n" + material(results)}
        if len(results) == 1:
            return {"draft": results[0]["answer"]}
        try:
            reply = with_fallback(model).invoke(
                [
                    SystemMessage(prompts.SYNTH_PROMPT),
                    HumanMessage(f"QUESTION: {last_question(state)}\n\nRESULTS:\n{material(results)}\n\nWrite the whole answer in {state["plan"].get("language") or answer_language(last_question(state))} (the language of the QUESTION), whatever language the RESULTS use."),
                ]
            )
            return {"draft": text_of(reply).strip()}
        except Exception:  # noqa: BLE001 - show the raw results instead
            return {"draft": material(results)}

    return synthesizer


def make_verifier(model):
    structured = with_fallback(model, Verdict)

    def verifier(state: MultiTaskState):
        results = latest_results(state)
        if all(r["status"] == "failed" for r in results):
            return {"verdict": {"verdict": "fail", "issues": ["All steps failed."], "redo_step_ids": []}}
        try:
            verdict = structured.invoke(
                [
                    SystemMessage(prompts.VERIFY_PROMPT),
                    HumanMessage(f"QUESTION: {last_question(state)}\n\nDRAFT:\n{state['draft']}\n\nRESULTS:\n{material(results)}"),
                ]
            ).model_dump()
        except Exception:  # noqa: BLE001 - never block the answer on the checker
            return {"verdict": {"verdict": "pass", "issues": ["The verifier is unavailable; the answer was not checked."], "redo_step_ids": []}}
        valid = {s["id"] for s in state["plan"]["steps"]}
        verdict["redo_step_ids"] = [i for i in verdict["redo_step_ids"] if i in valid]  # never a step outside the plan
        verdict["issues"] = [str(i)[:300] for i in verdict["issues"]][:5]
        return {"verdict": verdict}

    return verifier


def route_verdict(state: MultiTaskState) -> Literal["prepare_revision", "finalize"]:
    if state["verdict"]["verdict"] == "revise" and state["round"] < cfg.MAX_REVISIONS:
        return "prepare_revision"
    return "finalize"


def prepare_revision(state: MultiTaskState):
    flagged = state["verdict"]["redo_step_ids"]
    ids = flagged or [r["step_id"] for r in latest_results(state) if r["status"] != "ok"]
    if not ids:  # nothing a rerun could change: stop here
        return {"verdict": {**state["verdict"], "verdict": "pass"}, "target_ids": []}
    return {"round": state["round"] + 1, "target_ids": ids}


def finalize(state: MultiTaskState):
    text, verdict = state["draft"], state["verdict"]
    if verdict["verdict"] != "pass":
        text += "\n\nNote: this answer did not fully pass verification: " + "; ".join(verdict["issues"])
    results = latest_results(state)
    extra = {
        "plan": state["plan"],
        "verdict": verdict,
        "artifacts": [a for r in results for a in r.get("artifacts", [])],
        "results": [{"step": r["step_id"], "specialist": r["specialist"], "status": r["status"], "steps": r.get("steps", [])} for r in results],
    }
    return {"messages": [AIMessage(text, additional_kwargs=extra)]}


def build_specialists(model) -> dict:
    return {
        name: create_agent(
            model,
            tools=[TOOLS[name]],
            system_prompt=PROMPTS[name],
            response_format=SpecialistOutput,
            checkpointer=False,  # their messages are not part of the conversation checkpoint
            name=f"{name}_agent",
            middleware=agent_middleware(model),
        )
        for name in SPECIALISTS
    }


def build_plain_specialists(model) -> dict:
    """Same agents without structured output: fallback for providers (Groq) that 400 on it."""
    return {
        name: create_agent(model, tools=[TOOLS[name]], system_prompt=PROMPTS[name], checkpointer=False, name=f"{name}_plain", middleware=agent_middleware(model))
        for name in SPECIALISTS
    }


def build_multitask(model, specialists: dict | None = None, worker=None):
    """``model`` plans; ``worker`` (default ``model``) runs specialists, synthesizer and verifier."""
    worker = worker or model
    fallbacks = {} if specialists else build_plain_specialists(worker)
    specialists = specialists or build_specialists(worker)
    b = StateGraph(MultiTaskState)
    b.add_node("planner", make_planner(model))
    b.add_node("approval", approval)
    b.add_node("start_round", start_round)
    b.add_node("collect", lambda state: {})  # join point after a wave
    for name in SPECIALISTS:
        b.add_node(name, make_specialist(name, specialists[name], fallbacks.get(name)))
    b.add_node("synthesizer", make_synthesizer(worker))
    b.add_node("verifier", make_verifier(worker))
    b.add_node("prepare_revision", prepare_revision)
    b.add_node("finalize", finalize)

    targets = [*SPECIALISTS, "synthesizer"]
    b.add_edge(START, "planner")
    b.add_conditional_edges("planner", route_after_plan, ["approval", "start_round"])
    b.add_conditional_edges("start_round", next_wave, targets)
    for name in SPECIALISTS:
        b.add_edge(name, "collect")
    b.add_conditional_edges("collect", next_wave, targets)
    b.add_edge("synthesizer", "verifier")
    b.add_conditional_edges("verifier", route_verdict, ["prepare_revision", "finalize"])
    b.add_conditional_edges("prepare_revision", next_wave, targets)
    b.add_edge("finalize", END)
    return b.compile()  # the checkpointer is attached on the root graph
