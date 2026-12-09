"""What the final notify job of the upstream sync reports.

Every sync run is notified, success included; the receiver filters. The input
is the workflow's `toJSON(needs)`: each job's result and outputs. A run whose
only failure is the guard on a changed copied file is skipped here: the guard
job already sent `guard-upstream-changed` for it.
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Mapping, Optional

JOBS = ("detect", "regenerate", "branches", "guard")
BAD_RESULTS = ("failure", "cancelled")


def _json_list(text: Any) -> Optional[list]:
    if not isinstance(text, str) or not text:
        return None
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, list) else None


def _sha(value: Any) -> Optional[str]:
    return value if isinstance(value, str) and value else None


def decide(needs: Mapping[str, Any], dry_run: bool, run_link: str, upstream_branch: str) -> Dict[str, Any]:
    """problem, outcome, summary, items, context and skip for the notify action."""
    results = {job: (needs.get(job) or {}).get("result") for job in JOBS}
    outputs = {job: (needs.get(job) or {}).get("outputs") or {} for job in JOBS}
    guard_red = results["guard"] == "failure" and bool(_json_list(outputs["guard"].get("copied_changed")))
    failed = [job for job in JOBS if results[job] in BAD_RESULTS and not (job == "guard" and guard_red)]

    regen_out, detect_out = outputs["regenerate"], outputs["detect"]
    pushed = regen_out.get("pushed")
    if pushed in ("true", "false"):
        dev_changed: Optional[bool] = pushed == "true"
    elif results["regenerate"] == "skipped" and results["detect"] == "success":
        dev_changed = False
    else:
        dev_changed = None
    dev_sha = _sha(regen_out.get("dev_sha")) or _sha(detect_out.get("dev_sha"))
    previous = _sha(regen_out.get("old_sha")) or (_sha(detect_out.get("dev_sha")) if dev_changed is False else None)
    rebased = _json_list(outputs["branches"].get("rebased"))
    other = _json_list(outputs["guard"].get("other_changed"))
    context = {
        "parent_branch": upstream_branch or None,
        "dry_run": dry_run,
        "upstream_sha": _sha(detect_out.get("upstream_sha")),
        "dev_sha": dev_sha,
        "previous_dev_sha": previous,
        "dev_changed": dev_changed,
        "rebased_prs": [n for n in rebased if isinstance(n, int) and not isinstance(n, bool)]
        if rebased is not None else None,
        "guard_other_changed": [p for p in other if isinstance(p, str)] if other is not None else None,
    }

    if failed:
        items: List[Dict[str, str]] = []
        for job in failed:
            item = {"kind": "job", "id": f"{job}: {results[job]}"}
            if run_link:
                item["url"] = run_link
            items.append(item)
        lead = regen_out.get("notify_summary") or ""
        jobs = ", ".join(f"{job} {results[job] or 'unknown'}" for job in JOBS)
        return {
            "skip": False,
            "problem": regen_out.get("problem") or "sync-replay-failed",
            "outcome": "failure" if any(results[job] == "failure" for job in failed) else "cancelled",
            "summary": f"{lead + ' ' if lead else ''}Jobs: {jobs}.",
            "items": items,
            "context": context,
        }

    prefix = "Dry run: " if dry_run else ""
    if dev_changed:
        summary = f"DEV regenerated: {(previous or 'none')[:10]} -> {(dev_sha or '?')[:10]}"
    elif dry_run and results["regenerate"] == "success" and dev_sha:
        summary = f"{prefix}DEV computed at {dev_sha[:10]}, nothing pushed"
    else:
        summary = f"{prefix}Nothing moved: DEV unchanged"
    if context["upstream_sha"]:
        summary += f" (upstream {context['upstream_sha'][:10]})"
    if rebased:
        summary += f"; {len(rebased)} pull request(s) rebased"
    return {
        "skip": guard_red,
        "problem": "sync-done",
        "outcome": "success",
        "summary": summary,
        "items": [],
        "context": context,
    }
