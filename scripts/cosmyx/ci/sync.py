"""Cosmyx upstream sync: DEV is regenerated from upstream, never merged.

Usage:

    sync.py detect     [--upstream URL] [--upstream-branch main] [--dev DEV] [--replay PATH] [--force]
    sync.py regenerate [--dry-run] [--keep-local REF] [--work-dir DIR] [--force] [detect options]
    sync.py branches   [--dry-run] [--base DEV] [--previous DEV-previous] [--repo OWNER/NAME]
    sync.py outcome    [--needs-json JSON] [--dry-run] [--upstream-branch main]

DEV = upstream tip -> rename commit (`.github` moved to `.github_from_upstream`)
-> the commits of every branch of `.github/cosmyx/dev-replay.json`, in order.
`detect` tells whether upstream or a replayed branch moved since DEV was built
(the rename commit records both as trailers); `regenerate` computes the new DEV,
checks it, then force-pushes it with a lease and keeps the old tip as
`DEV-previous`; `branches` rebases the open pull requests onto the new DEV;
`outcome` turns the jobs' results into the run's notification.

Every command takes `--origin` (path or URL of the fork; default: this
repository on GitHub, authenticated with UPSTREAM_SYNC_TOKEN). Exit codes: 0
done or nothing to do, 1 refused or failed, 2 usage error, 3 safety refusal.
Details: wiki/cosmyx-ci/upstream-sync.md.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import (  # noqa: E402
    EXIT_OK, EXIT_SAFETY, EXIT_USAGE, CosmyxCIError, annotate, git, repo_root, run_main,
    set_output, write_summary,
)
from sync_lib import branches as branches_lib  # noqa: E402
from sync_lib import outcome as outcome_lib  # noqa: E402
from sync_lib import regenerate as regen  # noqa: E402
from sync_lib import replay_list, trailers  # noqa: E402
from sync_lib.github import TITLE_CONFLICTS, TITLE_REGENERATE, CONFLICT_MARKER, GitHub, run_url  # noqa: E402
from sync_lib.gitops import UPSTREAM_URL, Remote, WorkRepo, origin_remote  # noqa: E402
from utf8_stdio import use_utf8_stdio  # noqa: E402

DEV_REF = "refs/cosmyx/dev"
UPSTREAM_REF = "refs/cosmyx/upstream"
KEEP_REF = "refs/cosmyx/computed-dev"
# First-parent depths tried when looking for the rename commit of DEV.
DETECT_DEPTHS = (64, 4096)

BuiltFrom = Tuple[str, List[Tuple[str, str]]]


def make_github(repo: str) -> GitHub:
    """Seam for the tests, which replace it with a fake."""
    return GitHub(repo)


# ---------------------------------------------------------------------------
# Shared steps
# ---------------------------------------------------------------------------


def load_replay(path: Path) -> replay_list.ReplayList:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as error:
        raise CosmyxCIError(f"cannot read {path}: {error.strerror}", exit_code=EXIT_USAGE) from None
    return replay_list.parse(text)


def remote_tips(repo: WorkRepo, origin: Remote, upstream: Remote, upstream_branch: str, dev: str,
                branches: Sequence[str]) -> Tuple[str, Dict[str, str], Optional[str]]:
    """(upstream tip, {branch: tip} in replay order, DEV tip or None)."""
    up = repo.remote_heads(upstream, [upstream_branch])[upstream_branch]
    if up is None:
        raise CosmyxCIError(f"upstream has no branch {upstream_branch}")
    heads = repo.remote_heads(origin, [*branches, dev])
    missing = [b for b in branches if heads[b] is None]
    if missing:
        raise CosmyxCIError(f"replayed branches missing on the repository: {', '.join(missing)}. "
                            f"Push them or remove them from {replay_list.REPLAY_PATH}.")
    return up, {b: heads[b] for b in branches}, heads[dev]  # type: ignore[misc]


def dev_built_from(origin: Remote, dev: str) -> Optional[BuiltFrom]:
    """Inputs recorded by the newest first-parent rename commit of DEV, or None.

    Uses its own shallow scratch repository: a shallow history must never mix
    with the full one the regeneration computes from.
    """
    with WorkRepo.create() as repo:
        for depth in DETECT_DEPTHS:
            repo.fetch(origin, [f"+refs/heads/{dev}:{DEV_REF}"], depth=depth)
            records = regen.log_records(repo, ["--first-parent", DEV_REF])
            for sha, parents, message in records:
                # A replayed commit may carry the rename trailer too: only the
                # real rename commit counts (its parent is outside a shallow
                # history at the depth limit, so a deeper fetch finds it).
                if trailers.is_rename(message) and regen.is_valid_rename(repo, sha, parents, message):
                    return trailers.built_from(message)
            if len(records) < depth:
                return None
    return None


def compare(built: Optional[BuiltFrom], upstream: str, tips: Dict[str, str]) -> bool:
    """True when DEV was built from exactly these inputs."""
    return built is not None and built[0] == upstream and built[1] == list(tips.items())


# ---------------------------------------------------------------------------
# detect
# ---------------------------------------------------------------------------


def cmd_detect(args: argparse.Namespace) -> int:
    listed = load_replay(args.replay)
    origin, upstream = origin_remote(args.origin), Remote(args.upstream)
    with WorkRepo.create(args.work_dir) as repo:
        up, tips, dev_tip = remote_tips(repo, origin, upstream, args.upstream_branch, args.dev, listed.branches)
        built = dev_built_from(origin, args.dev) if dev_tip else None
    same = compare(built, up, tips)
    changed = args.force or not same
    set_output("changed", "true" if changed else "false")
    set_output("upstream_sha", up)
    set_output("upstream_branch", args.upstream_branch)
    set_output("dev_sha", dev_tip or "")
    set_output("replay", json.dumps(tips))
    rows = "\n".join(f"| `{b}` | `{s[:12]}` |" for b, s in tips.items())
    if not dev_tip:
        verdict = f"{args.dev} does not exist yet: it will be created."
    elif built is None:
        verdict = f"{args.dev} has no rename commit from the sync: it will be regenerated."
    elif same:
        verdict = "Nothing moved." + (" Forced: regenerating anyway." if args.force else "")
    else:
        verdict = f"Inputs moved since {args.dev} was built: it will be regenerated."
    write_summary(f"### Detect: inputs of {args.dev}\n{verdict}\n\n| Input | Tip |\n|---|---|\n"
                  f"| upstream `{args.upstream_branch}` | `{up[:12]}` |\n{rows}\n")
    return EXIT_OK


# ---------------------------------------------------------------------------
# regenerate
# ---------------------------------------------------------------------------


def _fetch_inputs(repo: WorkRepo, origin: Remote, upstream: Remote, upstream_branch: str,
                  branches: Sequence[str]) -> List[Tuple[str, str]]:
    refs = {b: f"refs/cosmyx/replay/{i}" for i, b in enumerate(branches)}
    repo.fetch(upstream, [f"+refs/heads/{upstream_branch}:{UPSTREAM_REF}"])
    repo.fetch_branches(origin, refs)
    return [(b, repo.out(["rev-parse", refs[b]])) for b in branches]


def compute(repo: WorkRepo, origin: Remote, upstream: Remote, upstream_branch: str,
            listed: replay_list.ReplayList) -> regen.Result:
    """Build DEV; when the built DEV lists other branches, build once more from that list."""
    branches = listed.branches
    for _ in range(2):
        tips = _fetch_inputs(repo, origin, upstream, upstream_branch, branches)
        result = regen.build(repo, repo.out(["rev-parse", UPSTREAM_REF]), tips)
        if result.replay_list.branches == branches:
            return result
        annotate("notice", f"The replayed branches change {replay_list.REPLAY_PATH}; building again from it.")
        branches = result.replay_list.branches
    raise CosmyxCIError(f"{replay_list.REPLAY_PATH} changes again after a second build; fix the list on "
                        "the replayed branch so it names itself.")


def keep_local(repo: WorkRepo, sha: str, ref: str) -> None:
    """Copy the computed DEV into the repository the command runs from, as `ref`."""
    repo.git(["update-ref", KEEP_REF, sha])
    target = Path.cwd()
    git(["fetch", "-q", "--no-tags", "--no-write-fetch-head", str(repo.path), f"+{KEEP_REF}:{ref}"], cwd=target)


def _report_regenerate_failure(args: argparse.Namespace, error: CosmyxCIError) -> None:
    problem = "sync-safety-refused" if error.exit_code == EXIT_SAFETY else "sync-replay-failed"
    set_output("problem", problem)
    set_output("notify_summary", f"DEV regeneration failed: {error}"[:300])
    if args.dry_run or not args.repo or error.exit_code == EXIT_USAGE:
        return
    body = (f"The last Cosmyx upstream sync could not regenerate DEV; DEV was left as it was.\n\n"
            f"- Run: {run_url()}\n- Problem: `{problem}`\n\n> {error}\n\n"
            "Fix the replayed branch (or the replay list), then start the sync by hand. This issue is "
            "closed by the next successful regeneration.")
    try:
        make_github(args.repo).report_issue(TITLE_REGENERATE, body, f"Still failing in {run_url()}: {error}")
    except CosmyxCIError as gh_error:
        annotate("warning", f"Could not open or update the issue: {gh_error}")


def _close_regenerate_issue(args: argparse.Namespace) -> None:
    if args.dry_run or not args.repo:
        return
    try:
        make_github(args.repo).close_issue(TITLE_REGENERATE, f"DEV regenerated by {run_url()}.")
    except CosmyxCIError as gh_error:
        annotate("warning", f"Could not close the issue: {gh_error}")


def _regenerate(args: argparse.Namespace) -> int:
    listed = load_replay(args.replay)
    origin, upstream = origin_remote(args.origin), Remote(args.upstream)
    with WorkRepo.create(args.work_dir) as repo:
        up, tips, old = remote_tips(repo, origin, upstream, args.upstream_branch, args.dev, listed.branches)
        if not args.force and old and compare(dev_built_from(origin, args.dev), up, tips):
            set_output("dev_sha", old)
            set_output("previous_sha", "")
            set_output("old_sha", old)
            set_output("pushed", "false")
            write_summary(f"### Regenerate: {args.dev}\nSkipped: {args.dev} `{old[:12]}` is already built "
                          "from these inputs.")
            _close_regenerate_issue(args)
            return EXIT_OK
        if old:
            # The old tip is pushed again as DEV-previous: its objects must be here.
            repo.fetch(origin, [f"+refs/heads/{args.dev}:{DEV_REF}"])
        result = compute(repo, origin, upstream, args.upstream_branch, listed)
        if args.keep_local:
            keep_local(repo, result.dev_sha, args.keep_local)
        unchanged = result.dev_sha == old
        pushed = False
        if unchanged:
            action = "unchanged (same commit), nothing pushed"
        elif args.dry_run:
            action = "computed, not pushed (dry run)"
        else:
            refspecs = [f"{result.dev_sha}:refs/heads/{args.dev}"]
            if old:
                refspecs.append(f"+{old}:refs/heads/{args.previous}")
            ok, message = repo.push(origin, refspecs, leases=[(f"refs/heads/{args.dev}", old or "")])
            if not ok and "stale info" in message:
                raise CosmyxCIError(f"{args.dev} moved on the repository during the run (lease refused); nothing "
                                    "was pushed. Start the sync again.")
            if not ok:
                raise CosmyxCIError(f"Pushing {args.dev} failed; nothing was pushed (atomic push): {message}")
            action = f"pushed; {args.previous} = `{old[:12]}`" if old else "pushed (first DEV)"
            pushed = True
    set_output("dev_sha", result.dev_sha)
    set_output("old_sha", old or "")
    set_output("pushed", "true" if pushed else "false")
    set_output("previous_sha", "" if unchanged or not old else old)
    rows = "\n".join(f"| `{b}` | `{s[:12]}` | {result.replayed[b]} |" for b, s in result.replay)
    write_summary(
        f"### Regenerate: {args.dev}\n{args.dev} `{result.dev_sha[:12]}` {action}.\n\n"
        f"Upstream `{result.upstream_sha[:12]}`, rename commit `{result.rename_sha[:12]}`.\n\n"
        f"| Replayed branch | Tip | Commits |\n|---|---|---|\n{rows}\n"
        + (f"\nKept locally as `{args.keep_local}`.\n" if args.keep_local else "")
    )
    _close_regenerate_issue(args)
    return EXIT_OK


def cmd_regenerate(args: argparse.Namespace) -> int:
    try:
        return _regenerate(args)
    except CosmyxCIError as error:
        _report_regenerate_failure(args, error)
        raise


# ---------------------------------------------------------------------------
# branches
# ---------------------------------------------------------------------------


def _conflict_comment(conflict: branches_lib.Conflict, base: str) -> str:
    head = (f"The Cosmyx upstream sync regenerated `{base}` but did not rebase this branch onto it "
            f"({conflict.reason}). The branch was left untouched.")
    if conflict.manual:
        fix = ("Rebase it by hand"
               + (f":\n\n```sh\ngit fetch origin\n{conflict.command}\n```\n\n" if conflict.command else ". ")
               + "Keep only this pull request's own commits, resolve, then force-push with a lease. "
               f"Never use GitHub's \"Update branch\" on this pull request: it merges `{base}` into the branch, "
               "and the sync cannot rebase such a history.")
        return f"{head}\n\n{fix}\n\nRun: {run_url()}"
    files = ""
    if conflict.files or conflict.command:
        files = "\n\nFiles in conflict:" + ("".join(f"\n- `{f}`" for f in conflict.files) or "\n- (no file listed)")
    if conflict.command:
        fix = (f"Fix it by hand:\n\n```sh\ngit fetch origin\n{conflict.command}\n```\n\nresolve, then "
               "force-push with a lease.")
    else:
        fix = "It is rebased by the next run once the cause above is gone."
    return f"{head}{files}\n\n{fix}\n\nRun: {run_url()}"


def cmd_branches(args: argparse.Namespace) -> int:
    if not args.repo:
        raise CosmyxCIError("--repo (or GITHUB_REPOSITORY) is required to list the pull requests",
                            exit_code=EXIT_USAGE)
    github = make_github(args.repo)
    origin = origin_remote(args.origin)
    with WorkRepo.create(args.work_dir, bare=False) as repo:
        # Every open PR: stacked ones target another PR's branch.
        pulls = github.open_pulls(None)
        outcome = branches_lib.rebase_pulls(repo, origin, pulls, args.repo, args.base, args.previous,
                                            args.dry_run)
    rebased = [p.number for p in outcome.rebased]
    conflicts = [c.pull.number for c in outcome.conflicts]
    set_output("rebased", json.dumps(rebased))
    set_output("conflicts", json.dumps(conflicts))
    items = [{"kind": "pr", "id": str(c.pull.number), "url": c.pull.url,
              "details": {"head": c.pull.branch, "parent_pr": c.parent, "conflict_files": list(c.files)}}
             for c in outcome.conflicts]
    set_output("notify_items", json.dumps(items))
    set_output("notify_summary", f"{len(conflicts)} pull request(s) to {args.base} in rebase conflict")
    if outcome.skipped_reason:
        annotate("notice", f"Skipped: {outcome.skipped_reason}")
        write_summary(f"### Branches: rebase onto {args.base}\nSkipped: {outcome.skipped_reason}.")
        return EXIT_OK

    verb = "Would rebase" if args.dry_run else "Rebased"
    lines = [f"### Branches: rebase onto {args.base}", ""]
    lines += [f"- {verb} #{p.number} `{p.branch}`" for p in outcome.rebased]
    lines += [f"- Conflict #{c.pull.number} `{c.pull.branch}`: {c.reason}"
              + (f" ({', '.join(c.files)})" if c.files else "") for c in outcome.conflicts]
    lines += [f"- Left #{p.number} `{p.branch}`: {why}" for p, why in outcome.left]
    if len(lines) == 2:
        lines.append(f"No open pull request to {args.base}.")
    write_summary("\n".join(lines))

    if outcome.conflicts:
        annotate("warning", f"{len(conflicts)} pull request(s) in rebase conflict: "
                            + ", ".join(f"#{n}" for n in conflicts))
    if args.dry_run:
        return EXIT_OK
    try:
        for conflict in outcome.conflicts:
            github.upsert_marked_comment(conflict.pull.number, CONFLICT_MARKER,
                                         _conflict_comment(conflict, args.base))
        if outcome.conflicts:
            body = (f"These pull requests to `{args.base}` could not be rebased onto the regenerated "
                    f"`{args.base}` and were left untouched (run {run_url()}):\n\n"
                    + "\n".join(f"- #{c.pull.number} `{c.pull.branch}`: {c.reason}" for c in outcome.conflicts)
                    + "\n\nEach one carries a comment with the files in conflict. This issue is closed by the "
                      "next run without conflict.")
            github.report_issue(TITLE_CONFLICTS, body, f"Run {run_url()}: still in conflict: "
                                + ", ".join(f"#{n}" for n in conflicts))
        else:
            github.close_issue(TITLE_CONFLICTS, f"No pull request in rebase conflict in {run_url()}.")
    except CosmyxCIError as gh_error:
        annotate("warning", f"Could not update the pull request comments or the issue: {gh_error}")
    return EXIT_OK


# ---------------------------------------------------------------------------
# outcome
# ---------------------------------------------------------------------------


def cmd_outcome(args: argparse.Namespace) -> int:
    raw = args.needs_json if args.needs_json is not None else os.environ.get("NEEDS_JSON", "{}")
    try:
        needs = json.loads(raw or "{}")
    except json.JSONDecodeError as error:
        raise CosmyxCIError(f"--needs-json is not JSON: {error.msg}", exit_code=EXIT_USAGE) from None
    if not isinstance(needs, dict):
        raise CosmyxCIError("--needs-json must be a JSON object", exit_code=EXIT_USAGE)
    link = run_url()
    decided = outcome_lib.decide(needs, args.dry_run, "" if link == "(local run)" else link, args.upstream_branch)
    set_output("skip", "true" if decided["skip"] else "false")
    set_output("problem", decided["problem"])
    set_output("outcome", decided["outcome"])
    set_output("summary", decided["summary"][:300])
    set_output("items", json.dumps(decided["items"]))
    set_output("context", json.dumps(decided["context"]))
    write_summary(f"### Outcome\n{decided['outcome']}: {decided['summary']}"
                  + ("\nLeft to the guard's own notification." if decided["skip"] else ""))
    return EXIT_OK


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # type: ignore[override]
        self.print_usage(sys.stderr)
        raise CosmyxCIError(f"usage: {message}", exit_code=EXIT_USAGE)


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="sync.py", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True, parser_class=_Parser)

    base = _Parser(add_help=False)
    base.add_argument("--origin", help="path or URL of the fork (default: GITHUB_REPOSITORY with the sync token)")
    base.add_argument("--work-dir", type=Path, help="scratch repository to reuse (default: a temporary folder)")

    inputs = _Parser(add_help=False)
    inputs.add_argument("--upstream", default=UPSTREAM_URL, help="upstream repository URL or path")
    inputs.add_argument("--upstream-branch", default="main")
    inputs.add_argument("--dev", default="DEV", help="branch regenerated (default DEV)")
    inputs.add_argument("--replay", type=Path, default=repo_root() / replay_list.REPLAY_PATH,
                        help="replay list (default: the checkout's .github/cosmyx/dev-replay.json)")
    inputs.add_argument("--force", action="store_true", help="regenerate even when nothing moved")

    sub.add_parser("detect", parents=[base, inputs], help="tell whether DEV must be regenerated")

    r = sub.add_parser("regenerate", parents=[base, inputs], help="rebuild and push DEV")
    r.add_argument("--dry-run", action="store_true", help="compute and check, push nothing")
    r.add_argument("--keep-local", metavar="REF", help="also store the computed DEV as REF in the current repository")
    r.add_argument("--previous", default="DEV-previous", help="branch that keeps the old DEV tip")
    r.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY"), help="owner/name for the failure issue")

    b = sub.add_parser("branches", parents=[base], help="rebase the open pull requests onto DEV")
    b.add_argument("--dry-run", action="store_true", help="rebase locally, push and comment nothing")
    b.add_argument("--base", default="DEV")
    b.add_argument("--previous", default="DEV-previous")
    b.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY"), help="owner/name of the pull requests")

    o = sub.add_parser("outcome", help="notification of the run from toJSON(needs)")
    o.add_argument("--needs-json", help="toJSON(needs) of the notify job (default: $NEEDS_JSON)")
    o.add_argument("--dry-run", action="store_true", help="the run was a dry run")
    o.add_argument("--upstream-branch", default="main", help="upstream branch DEV is built from")
    return parser


COMMANDS = {"detect": cmd_detect, "regenerate": cmd_regenerate, "branches": cmd_branches,
            "outcome": cmd_outcome}


def main(argv: Optional[Sequence[str]] = None) -> int:
    def body() -> int:
        args = build_parser().parse_args(argv)
        return COMMANDS[args.command](args)

    return run_main(body)


if __name__ == "__main__":
    use_utf8_stdio()
    sys.exit(main())
