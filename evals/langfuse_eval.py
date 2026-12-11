"""Langfuse datasets and experiment runs for the chat test sets in evals/data/.

  python evals/langfuse_eval.py upload                      # create/update the 2 datasets (no LLM calls)
  python evals/langfuse_eval.py run                         # 3 questions per mode (9 in total)
  python evals/langfuse_eval.py run --per-mode 0            # every item; costs more Claude calls
  python evals/langfuse_eval.py score                       # judge answers already in Langfuse (Haiku only)

Needs LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY / LANGFUSE_BASE_URL in .env. Scoring is done in
Langfuse (LLM-as-a-judge evaluators on the dataset runs), comparing output with expected_output.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

SETS = {
    "relevance": ("adashboard-answer-relevance", ROOT / "evals/data/answer_relevance.jsonl", "reference_facts"),
    "completeness": ("adashboard-completeness", ROOT / "evals/data/completeness.jsonl", "parts"),
}


JUDGE_MODEL = "claude-haiku-4-5-20251001"
EVALUATORS = {"adashboard-answer-relevance": "answer_relevance", "adashboard-completeness": "completeness"}
JSON_REPLY = '\n\nReply with JSON only: {"score": <number 0 to 1>, "reason": "<one sentence>"}'


def rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def upload(lf) -> None:
    for dataset, path, expected_key in SETS.values():
        lf.create_dataset(name=dataset, description=f"From {path.name}")
        items = rows(path)
        for row in items:
            meta = {k: v for k, v in row.items() if k not in ("question", "mode", expected_key)}
            lf.create_dataset_item(
                dataset_name=dataset,
                id=f"{dataset}-{row['id']}",  # fixed id: re-uploading updates instead of duplicating
                input={"question": row["question"], "mode": row["mode"]},
                expected_output=row[expected_key],
                metadata=meta,
            )
        print(f"{dataset}: {len(items)} items")


def ask(question: str, mode: str) -> str:
    """One chat turn as the UI would run it; a plan waiting for approval is approved as is."""
    from backend.chat import service

    request = {"dataset_id": "gold", "source": "csv", "user_id": "eval"}
    response = list(service.chat(question, mode, None, request))[-1]["response"]
    if response["status"] == "pending_approval":
        response = list(service.resume(response["session_id"], "approve", "", request))[-1]["response"]
    return response.get("answer", "")


def pick(items: list, per_mode: int) -> list:
    """Up to ``per_mode`` items per mode, one of each kind (answerable, no_data, ...) first."""
    if per_mode <= 0:
        return items
    picked: list = []
    for first_of_kind in (True, False):
        for item in items:
            mode, kind = item.input["mode"], (item.metadata or {}).get("kind")
            same_mode = [p for p in picked if p.input["mode"] == mode]
            new_kind = kind not in {(p.metadata or {}).get("kind") for p in same_mode}
            if item not in picked and len(same_mode) < per_mode and (new_kind or not first_of_kind):
                picked.append(item)
    return picked


def run(lf, name: str, per_mode: int) -> None:
    """One experiment per mode (e.g. 'adashboard-answer-relevance - deepdive'), ``per_mode`` items each."""
    dataset_name = SETS[name][0]
    items = pick(sorted(lf.get_dataset(dataset_name).items, key=lambda i: i.id), per_mode)  # R01, R02, ... order
    for mode in dict.fromkeys(i.input["mode"] for i in items):
        batch = [i for i in items if i.input["mode"] == mode]
        print(f"{dataset_name} - {mode}: {[i.id for i in batch]}")
        result = lf.run_experiment(
            name=f"{dataset_name} - {mode}",
            data=batch,
            task=lambda *, item, **_: ask(item.input["question"], item.input["mode"]),
            max_concurrency=1,  # one at a time: Anthropic rate limits and a readable bill
        )
        print(result.format())


def score(lf) -> None:
    """Score experiment answers already in Langfuse with the Langfuse evaluator prompts, judged
    here with Haiku: no agent rerun. Items that already have the score are skipped."""
    from genbi.llm import _anthropic_chat, parse_json

    api = lf.api
    prompts = {e.name: "\n\n".join(m.content for m in e.prompt) for e in api.evaluators.list().data}
    expected = {i.id: i.expected_output for dataset, _, _ in SETS.values() for i in lf.get_dataset(dataset).items}
    names = {lf.get_dataset(dataset).id: evaluator for dataset, evaluator in EVALUATORS.items()}
    # shortcut: first 100 runs only, page through them when there are more.
    runs = api.observations.get_many(name="experiment-item-run", limit=100, fields="core,basic,io,metadata").data
    for obs in runs:
        o = obs if isinstance(obs, dict) else obs.dict()
        meta = o.get("metadata") if isinstance(o.get("metadata"), dict) else {}
        name = names.get(meta.get("dataset_id"))
        if not name or not o.get("output") or api.scores.get_many(trace_id=o["traceId"], observation_id=o["id"], name=name, limit=1).data:
            continue  # unknown dataset, cancelled before it answered, or already scored
        prompt = (
            prompts[name]
            .replace("{{input}}", json.dumps(o.get("input"), ensure_ascii=False, default=str))
            .replace("{{expected_output}}", json.dumps(expected.get(meta.get("dataset_item_id")), ensure_ascii=False))
            .replace("{{output}}", str(o["output"]))
        ) + JSON_REPLY
        verdict = parse_json(_anthropic_chat([{"role": "user", "content": prompt}], JUDGE_MODEL))
        value = max(0.0, min(1.0, float(verdict["score"])))
        reason = str(verdict.get("reason", ""))[:500]
        lf.create_score(name=name, value=value, trace_id=o["traceId"], observation_id=o["id"], comment=reason)
        print(meta.get("id"), name, value, reason)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["upload", "run", "score"])
    parser.add_argument("--set", choices=[*SETS, "all"], default="all")
    parser.add_argument("--per-mode", type=int, default=3, help="questions per mode, 0 = all")
    args = parser.parse_args()

    from langfuse import get_client

    lf = get_client()
    if not lf.auth_check():
        sys.exit("Langfuse keys are missing or wrong: set LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY / LANGFUSE_BASE_URL.")
    if args.command == "upload":
        upload(lf)
    elif args.command == "score":
        score(lf)
    else:
        for name in SETS if args.set == "all" else [args.set]:
            run(lf, name, args.per_mode)
    lf.flush()


if __name__ == "__main__":
    main()
