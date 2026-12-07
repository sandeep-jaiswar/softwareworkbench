"""Run public JevBench tasks through SoftwareWorkbench.

This is an integration harness, not an official JevBench leaderboard runner.
It preserves JevBench's task and scoring contracts while recording each model
decision inside SoftwareWorkbench's event log for replay and reliability data.

Examples:
  python examples/jevbench_workbench_adapter.py --tasks build/jevbench-upstream2/datasets/public/original.jsonl --limit 10
  python examples/jevbench_workbench_adapter.py --tasks build/jevbench-upstream2/datasets/public/original.jsonl --endpoint http://127.0.0.1:8000/v1 --model Qwen/Qwen3-8B
"""

from __future__ import annotations

import argparse
import json
import time
import urllib.error
import urllib.request
from pathlib import Path

from softwareworkbench.runtime import Decision
from softwareworkbench.workbench import SoftwareWorkbench

from jevbench.scoring import score_task
from jevbench.summarize import summarize
from jevbench.tasks import dataset_hash, load_jsonl


class FixedDecisionEngine:
    def decide(self, state):
        return Decision("implement", {"task": state.facts["task"]},
                        "Evaluate the JevBench task once.", "jevbench-v1")


class ModelProvider:
    provider_name = "jevbench-model-provider"

    def __init__(self, endpoint: str | None, model: str):
        self.endpoint = endpoint.rstrip("/") if endpoint else None
        self.model = model

    @staticmethod
    def _request_body(task, model):
        labels = [str(label) for label in task.labels]
        question = task.question
        criteria = question.get("criteria")
        if question["type"] == "score":
            legend = "\n".join(f"{label}: {criteria[int(label)]}" for label in labels)
            prompt = f"{question['instructions']}\n\nLevels:\n{legend}\n\n"
        else:
            options = []
            if isinstance(criteria, dict):
                for label in labels:
                    description = criteria.get({"yes": "true", "no": "false"}.get(label, label))
                    options.append(f"- {label}: {description}" if description else f"- {label}")
            else:
                options = [f"- {label}" for label in labels]
            prompt = f"{question['instructions']}\n\nOptions:\n" + "\n".join(options) + "\n\n"
        prompt += f"Output probabilities over exactly these keys: {json.dumps(labels)}."
        schema = {"type": "object", "properties": {
            "probabilities": {"type": "object",
                              "properties": {label: {"type": "number"} for label in labels},
                              "required": labels, "additionalProperties": False}},
            "required": ["probabilities"], "additionalProperties": False}
        return {"model": model, "messages": [
            {"role": "system", "content": "Output only JSON with probabilities for every option."},
            {"role": "user", "content": f"State:\n{json.dumps(task.state, ensure_ascii=False)}\n\n{prompt}"},
        ], "response_format": {"type": "json_schema", "json_schema": {
            "name": "distribution", "schema": schema, "strict": True}},
            "temperature": 0, "max_tokens": 4096}

    def implement(self, decision):
        task = decision.arguments["task"]
        labels = [str(label) for label in task["labels"]]
        started = time.perf_counter()
        if self.endpoint is None:
            # A transparent smoke-test baseline: valid but uninformative.
            probs = {label: 1.0 / len(labels) for label in labels}
            return {"ok": True, "model": "uniform-smoke-baseline", "probabilities": probs,
                    "latency_s": time.perf_counter() - started, "cost_usd": None,
                    "cost_basis": "unpriced_uniform_smoke_baseline"}
        body = self._request_body(SimpleTask(task), self.model)
        request = urllib.request.Request(
            f"{self.endpoint}/chat/completions", data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                parsed = json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            return {"ok": False, "model": self.model, "error": type(exc).__name__,
                    "probabilities": {}, "latency_s": time.perf_counter() - started,
                    "cost_usd": None, "cost_basis": "endpoint_error"}
        content = parsed.get("choices", [{}])[0].get("message", {}).get("content", "")
        try:
            obj = json.loads(content)
            probs = obj["probabilities"]
            ok = isinstance(probs, dict)
        except (json.JSONDecodeError, KeyError, TypeError, IndexError):
            probs, ok = {}, False
        usage = parsed.get("usage", {})
        return {"ok": ok, "model": parsed.get("model", self.model), "probabilities": probs,
                "latency_s": time.perf_counter() - started, "usage": usage,
                "cost_usd": None, "cost_basis": "provider_price_not_configured"}


class SimpleTask:
    """Small attribute adapter so the provider can reuse JevBench request logic."""
    def __init__(self, data):
        self.labels = data["labels"]
        self.question = data["question"]
        self.state = data["state"]


def run(tasks, endpoint, model):
    records = []
    reliability = {"completed": 0, "replay_matches": 0, "event_count": 0, "repairs": 0}
    provider = ModelProvider(endpoint, model)
    for task in tasks:
        workbench = SoftwareWorkbench(provider, engine=FixedDecisionEngine(),
                                      policy_version="jevbench-v1", enforce_policy_version=True,
                                      model_name=model, include_semantic_tools=False)
        started = time.perf_counter()
        state = workbench.run("Evaluate JevBench decision", initial_facts={
            "task": {"id": task.id, "state": task.state, "question": task.question,
                     "labels": task.labels},
        })
        elapsed = time.perf_counter() - started
        result = state.facts.get("probabilities", {})
        scored = score_task(result, task)
        events = workbench.log.all()
        reliability["completed"] += int(state.completed)
        reliability["replay_matches"] += int(workbench.replay().facts.get("probabilities") == result)
        reliability["event_count"] += len(events)
        reliability["repairs"] += sum(event.kind == "run.repair_requested" for event in events)
        records.append({"task_id": task.id, "ok": bool(state.completed and state.facts.get("ok", False)),
                        "model": state.facts.get("model", model), "probs": scored.get("probs"),
                        "valid": scored.get("valid", False), "strict_valid": scored.get("strict_valid", False),
                        "renormalized": scored.get("renormalized", False), "correct": scored.get("correct"),
                        "predicted": scored.get("predicted"), "latency_s": elapsed,
                        "cost_usd": state.facts.get("cost_usd"),
                        "cost_basis": state.facts.get("cost_basis", "unknown"),
                        "probs_source": "verbalized" if endpoint else "synthetic"})
    return records, reliability


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--tasks", required=True, help="one or more comma-separated JevBench JSONL files")
    parser.add_argument("--endpoint", help="OpenAI-compatible base URL, e.g. http://127.0.0.1:8000/v1")
    parser.add_argument("--model", default="local-model")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--output", default="build/jevbench-workbench-summary.json")
    args = parser.parse_args()
    tasks = []
    for path in args.tasks.split(","):
        tasks.extend(load_jsonl(path))
    if args.limit:
        tasks = tasks[:args.limit]
    records, reliability = run(tasks, args.endpoint, args.model)
    summary = summarize(tasks, records, None, headline_only=False)
    output = {"benchmark": "jevbench-workbench-integration", "dataset_hash": dataset_hash(tasks),
              "summary": summary, "softwareworkbench": reliability,
              "official_score_claim": False}
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
