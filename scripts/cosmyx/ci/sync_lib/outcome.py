"""What the notification of one sync target reports (decisions 0253, 0254).

Every target of every sync run is notified, success included; the receiver
filters. The input is `toJSON(steps)` of the target's job: each step's outcome
and outputs. A run whose only failure is the guard on a changed copied file is
skipped here: the guard step already sent `guard-upstream-changed` for it.
A failed step that names its own problem (regenerate, or twin with
`twin-behind` when the twin cannot be compared) sends that problem; the first
one in run order wins.

The Cosmyx DEV workflow (dev.yml) reports through the same function, with its
own steps (`DEV_STEPS`), its job name and the twin it rebuilt in the context.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence

# Step ids of the target job, in run order.
STEPS = ("detect", "regenerate", "branches", "releases", "twin", "guard")
# Step ids of the Cosmyx DEV job (dev.yml), in run order.
DEV_STEPS = ("publisher", "inputs", "twin", "land", "regenerate", "guard", "branches")
DEV_JOB = "Rebuild DEV"
BAD_RESULTS = ("failure", "cancelled")


def job_name(target: str) -> str:
    """Display name of the target's job in upstream-sync.yml (`Sync ${{ matrix.target }}`)."""
    return f"Sync {target}"


def _json_list(text: Any) -> Optional[list]:
    if not isinstance(text, str) or not text:
        return None
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, list) else None


def _named_items(outputs: Mapping[str, Any]) -> Optional[list]:
    """The items a step handed over: from the file its notify_items_file output names, else notify_items."""
    path = outputs.get("notify_items_file")
    if isinstance(path, str) and path:
        try:
            return _json_list(Path(path).read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            return None
    return _json_list(outputs.get("notify_items"))


def _sha(value: Any) -> Optional[str]:
    return value if isinstance(value, str) and value else None


def _result(step: Any) -> Optional[str]:
    if not isinstance(step, dict):
        return None
    value = step.get("outcome", step.get("result"))
    return value if isinstance(value, str) else None


def _outputs(step: Any) -> Dict[str, Any]:
    outputs = step.get("outputs") if isinstance(step, dict) else None
    return outputs if isinstance(outputs, dict) else {}


def decide(steps: Mapping[str, Any], dry_run: bool, run_link: str, target: str,
           upstream_ref: str, order: Sequence[str] = STEPS, job: Optional[str] = None,
           extra: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    """problem, outcome, summary, items, context and skip for the notify action.

    `order` lists the job's step ids, `job` is its display name (default: the
    sync's per-target job) and `extra` adds context keys.
    """
    every = tuple(dict.fromkeys((*order, *STEPS)))
    results = {step: _result(steps.get(step)) for step in every}
    outputs = {step: _outputs(steps.get(step)) for step in every}
    guard_red = results["guard"] == "failure" and bool(_json_list(outputs["guard"].get("copied_changed")))
    failed = [step for step in order if results[step] in BAD_RESULTS and not (step == "guard" and guard_red)]

    regen_out, detect_out = outputs["regenerate"], outputs["detect"]
    pushed = regen_out.get("pushed")
    if pushed in ("true", "false"):
        changed: Optional[bool] = pushed == "true"
    elif results["regenerate"] == "skipped" and results["detect"] == "success":
        changed = False
    else:
        changed = None
    tip = _sha(regen_out.get("dev_sha")) or _sha(detect_out.get("dev_sha"))
    previous = _sha(regen_out.get("old_sha")) or (_sha(detect_out.get("dev_sha")) if changed is False else None)
    other = _json_list(outputs["guard"].get("other_changed"))
    ref = upstream_ref or None
    context = {
        # parent_branch kept for receivers written for the first sync: the upstream reference.
        "parent_branch": ref,
        "target": target or None,
        "upstream_ref": ref,
        "dry_run": dry_run,
        # The commit the target was built on: regenerate's when it ran (it follows a reference moved by
        # the replayed branches), detect's otherwise, so it always matches the reference named above.
        "upstream_sha": _sha(regen_out.get("upstream_sha")) or _sha(detect_out.get("upstream_sha")),
        "dev_sha": tip,
        "previous_dev_sha": previous,
        "dev_changed": changed,
        # The sync never rebases a pull request any more (decision 0254).
        "rebased_prs": [],
        "guard_other_changed": [p for p in other if isinstance(p, str)] if other is not None else None,
    }
    context.update(extra or {})

    if failed:
        item: Dict[str, str] = {"kind": "job",
                                "id": f"{job or job_name(target)}: "
                                      f"{'failure' if any(results[s] == 'failure' for s in failed) else 'cancelled'}"}
        if run_link:
            item["url"] = run_link
        items: List[Dict[str, str]] = [item]
        named = next((outputs[step] for step in failed if outputs[step].get("problem")), {})
        # A step that names its own problem may list what it is about (twin-conflict: the commit and files).
        items += [i for i in (_named_items(named) or []) if isinstance(i, dict)]
        lead = named.get("notify_summary") or ""
        listed = ", ".join(f"{step} {results[step] or 'unknown'}" for step in order)
        return {
            "skip": False,
            "problem": named.get("problem") or "sync-replay-failed",
            "outcome": "failure" if any(results[step] == "failure" for step in failed) else "cancelled",
            "summary": f"{target}: {lead + ' ' if lead else ''}Steps: {listed}.",
            "items": items,
            "context": context,
        }

    prefix = "Dry run: " if dry_run else ""
    if detect_out.get("manual") == "true":
        summary = f"{prefix}{target} is manual: the schedule never regenerates it (Cosmyx DEV workflow)"
    elif changed:
        summary = f"{target} regenerated: {(previous or 'none')[:10]} -> {(tip or '?')[:10]}"
    elif dry_run and results["regenerate"] == "success" and tip:
        summary = f"{prefix}{target} computed at {tip[:10]}, nothing pushed"
    else:
        summary = f"{prefix}Nothing moved: {target} unchanged"
    if context["upstream_sha"]:
        summary += f" (upstream {ref or '?'} {context['upstream_sha'][:10]})"
    return {
        "skip": guard_red,
        "problem": "sync-done",
        "outcome": "success",
        "summary": summary,
        "items": [],
        "context": context,
    }
