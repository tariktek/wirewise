"""Presentation adapter for the maker desk; preserves the existing node-event protocol.

The desk shows steps, agents and log lines in the user's language, so this adapter sends no UI text:
each `log` event carries a `key` and its data (node, step, codes, counts), and the page words it from
its `en`/`tr` i18n object. Agent events carry the graph node; the page names it.
"""
from __future__ import annotations

from collections.abc import Iterator


def _log(level: str, key: str, **data) -> dict:
    return {"type": "log", "level": level, "key": key, **data}


def desk_events(events: Iterator[dict], resumed: bool = False) -> Iterator[dict]:
    """Turn node events into desk steps and keyed log lines. `resumed`: the stream goes on with a plan
    that paused for the user (`interrupt`)."""
    yield {"type": "step", "step": "parts", "status": "start"}
    yield _log("info", "start", resumed=resumed)
    stage = "parts"

    def switch(node: str) -> Iterator[dict]:
        nonlocal stage
        next_stage = "wiring" if node.startswith("wiring_") else "parts"
        if next_stage != stage:
            yield {"type": "step", "step": stage, "status": "done"}
            yield {"type": "step", "step": next_stage, "status": "start"}
            stage = next_stage

    for event in events:
        if event["type"] == "agent":
            node = event["node"]
            yield from switch(node)
            yield {"type": "agent", "node": node, "status": "start"}
            if not node.endswith("_approval"):  # an approval is the user's own step, no agent works
                yield _log("info", "working", node=node)
            continue
        if event["type"] == "error":
            yield event
            return
        if event["type"] == "interrupt":
            # The plan paused for the user: the spec's questions, or the parts list to approve. The page
            # answers via POST /api/plan/{thread_id}/resume?format=desk.
            questions = len((event.get("spec") or {}).get("clarifying_questions") or [])
            yield _log("warn", "paused", stage=event.get("stage", ""), questions=questions)
            yield event
            return
        if event["type"] == "result":
            result = event["data"]
            if stage != "validate":
                yield {"type": "step", "step": stage, "status": "done"}
                yield {"type": "step", "step": "validate", "status": "start"}
            yield {"type": "bom", "data": result["bom"]}
            yield {"type": "wiring", "data": result["wiring"]}
            yield {"type": "validation", "data": result["validation"]}
            errors = sum(len(v["errors"]) for v in result["validation"].values())
            warnings = sum(len(v["warnings"]) for v in result["validation"].values())
            yield _log("warn" if errors or warnings else "ok", "summary", errors=errors, warnings=warnings)
            yield {"type": "step", "step": "validate", "status": "done"}
            yield {"type": "step", "step": "print", "status": "start"}
            yield {"type": "done", "data": result}
            return
        if event["type"] != "progress":
            continue
        node, step = event["node"], event["step"]
        yield {"type": "agent", "node": node, "status": "done"}
        yield from switch(node)
        if event.get("retry"):
            # Codes from the checks, or none: the reviewer sent the step back with its feedback.
            yield _log("fix", "retry", step=step, node=node, codes=event.get("codes") or [])
        elif event.get("codes"):
            yield _log("warn", "codes", step=step, node=node, codes=event["codes"])
        elif event.get("skipped"):
            yield _log("info", "skipped", step=step, node=node, reason=event["skipped"])
        elif node.endswith("_approval"):
            yield _log("ok", "approved", step=step, node=node, edited=bool(event.get("edited")))
        elif node == "parts_finder":
            yield _log("ok" if not event.get("failed") else "warn", "finder", node=node,
                       found=event.get("found") or [], failed=event.get("failed") or [])
        elif node == "research_search":
            yield _log("info", "searched", node=node, hits=event.get("hits", 0))
        elif node == "topology_search":
            yield _log("info", "topologies", node=node, topologies=event.get("topologies") or [],
                       requested=event.get("requested", ""))
        elif node == "spec_checks" and event.get("architecture"):
            yield _log("ok", "architecture", step=step, node=node, architecture=event["architecture"],
                       topology=event.get("topology", ""))
        elif node.endswith("_checks"):
            yield _log("ok", "checked", step=step, node=node)
        elif node.endswith("_reviewer"):
            yield _log("ok", "reviewed", step=step, node=node, major=event.get("major", 0), minor=event.get("minor", 0))
        else:
            yield _log("info", "ready", step=step, node=node)
        for key in ("bom", "wiring"):
            if event.get(key):
                yield {"type": key, "data": event[key]}
