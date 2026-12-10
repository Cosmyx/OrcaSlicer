"""Cosmyx upstream sync: each target branch is regenerated from upstream, never merged.

Usage:

    sync.py targets    [--config PATH]
    sync.py detect     --target NAME [--config PATH] [--upstream URL] [--force]
    sync.py regenerate --target NAME [--dry-run] [--keep-local REF] [--built-config PATH] [--work-dir DIR] [--force]
                       [detect options]
    sync.py branches   --target NAME [--dry-run] [--repo OWNER/NAME]
    sync.py releases   --target NAME [--dry-run] [--upstream-repo OWNER/NAME] [--upstream-ref REF]
    sync.py outcome    --target NAME [--steps-json JSON] [--dry-run] [--upstream-ref REF]
    sync.py twin       --target NAME [--config PATH] [--origin URL]

The targets live in `.github/cosmyx/sync-targets.json`. A target = its
upstream reference (a branch such as `main`, or a tag such as `v2.5.3`) ->
rename commit (`.github` moved to `.github_from_upstream`) -> the commits of
its replayed branches, in order. `targets` lists them for the workflow matrix;
`detect` tells whether the upstream reference or a replayed branch moved since
the target was built (the rename commit records both as trailers);
`regenerate` computes the target, checks it, then force-pushes it with a lease
and keeps the old tip on its previous branch (its outputs name the upstream
reference, commit and CI branch it was built on, which every later step of the
run follows); `branches` tests whether the
open pull requests to the target still rebase onto it and reports the ones
that do not, with one comment each (it never pushes); `releases` reports a
stable upstream release newer than the tag a target is pinned to, on every run
while one exists (the receiver deduplicates); `outcome` turns the steps'
results into the target's notification; `twin` reports the CI commits a
target's twin CI branch has not replayed from its source branch yet (rebuilt
by hand with `twin.py rebuild`). No command opens a GitHub issue.

Every git command takes `--origin` (path or URL of the fork; default: this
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
    EXIT_FAILED, EXIT_OK, EXIT_SAFETY, EXIT_USAGE, CosmyxCIError, annotate, git, repo_root, run_main,
    set_output, write_summary,
)
from sync_lib import branches as branches_lib  # noqa: E402
from sync_lib import outcome as outcome_lib  # noqa: E402
from sync_lib import regenerate as regen  # noqa: E402
from sync_lib import releases as releases_lib  # noqa: E402
from sync_lib import targets as targets_lib  # noqa: E402
from sync_lib import trailers  # noqa: E402
from sync_lib import twins as twins_lib  # noqa: E402
from sync_lib.github import CONFLICT_MARKER, GitHub, run_url  # noqa: E402
from sync_lib.gitops import UPSTREAM_REPO, UPSTREAM_URL, Remote, WorkRepo, origin_remote  # noqa: E402
from utf8_stdio import use_utf8_stdio  # noqa: E402

DEV_REF = "refs/cosmyx/dev"
UPSTREAM_REF = "refs/cosmyx/upstream"
KEEP_REF = "refs/cosmyx/computed-dev"
# First-parent depths tried when looking for the rename commit of a target.
DETECT_DEPTHS = (64, 4096)

BuiltFrom = Tuple[str, List[Tuple[str, str]]]


def make_github(repo: str) -> GitHub:
    """Seam for the tests, which replace it with a fake."""
    return GitHub(repo)


# ---------------------------------------------------------------------------
# Shared steps
# ---------------------------------------------------------------------------


def load_config(path: Path) -> targets_lib.SyncConfig:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as error:
        raise CosmyxCIError(f"cannot read {path}: {error.strerror}", exit_code=EXIT_USAGE) from None
    return targets_lib.parse(text)


def load_target(args: argparse.Namespace) -> Tuple[targets_lib.SyncConfig, targets_lib.Target]:
    config = load_config(args.config)
    return config, config.require(args.target)


def remote_tips(repo: WorkRepo, origin: Remote, upstream: Remote, target: targets_lib.Target,
                branches: Sequence[str]) -> Tuple[Tuple[str, str, str], Dict[str, str], Optional[str]]:
    """((upstream full ref, kind, commit), {branch: tip} in replay order, target tip or None)."""
    up = repo.upstream_ref(upstream, target.upstream_ref)
    heads = repo.remote_heads(origin, [*branches, target.branch])
    missing = [b for b in branches if heads[b] is None]
    if missing:
        raise CosmyxCIError(f"replayed branches missing on the repository: {', '.join(missing)}. "
                            f"Push them or remove them from {targets_lib.CONFIG_PATH}.")
    return up, {b: heads[b] for b in branches}, heads[target.branch]  # type: ignore[misc]


def dev_built_from(origin: Remote, branch: str) -> Optional[BuiltFrom]:
    """Inputs recorded by the newest first-parent rename commit of `branch`, or None.

    Uses its own shallow scratch repository: a shallow history must never mix
    with the full one the regeneration computes from.
    """
    with WorkRepo.create() as repo:
        for depth in DETECT_DEPTHS:
            repo.fetch(origin, [f"+refs/heads/{branch}:{DEV_REF}"], depth=depth)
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
    """True when the target was built from exactly these inputs."""
    return built is not None and built[0] == upstream and built[1] == list(tips.items())


# ---------------------------------------------------------------------------
# targets
# ---------------------------------------------------------------------------


def cmd_targets(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    set_output("names", json.dumps([t.branch for t in config.targets]))
    rows = "\n".join(f"| `{t.branch}` | `{t.upstream_ref}` | {', '.join(f'`{b}`' for b in t.replay)} "
                     f"| `{t.previous}` |" for t in config.targets)
    write_summary("### Sync targets\n\n| Target | Upstream reference | Replayed | Previous |\n|---|---|---|---|\n"
                  f"{rows}\n")
    return EXIT_OK


# ---------------------------------------------------------------------------
# detect
# ---------------------------------------------------------------------------


def cmd_detect(args: argparse.Namespace) -> int:
    _config, target = load_target(args)
    origin, upstream = origin_remote(args.origin), Remote(args.upstream)
    with WorkRepo.create(args.work_dir) as repo:
        (_ref, kind, up), tips, dev_tip = remote_tips(repo, origin, upstream, target, target.replay)
        built = dev_built_from(origin, target.branch) if dev_tip else None
    same = compare(built, up, tips)
    changed = args.force or not same
    name = target.branch
    set_output("changed", "true" if changed else "false")
    set_output("target", name)
    set_output("upstream_sha", up)
    set_output("upstream_ref", target.upstream_ref)
    set_output("upstream_kind", kind)
    set_output("dev_sha", dev_tip or "")
    set_output("replay", json.dumps(tips))
    # The last replayed branch carries the CI files that win, the guard state among them.
    set_output("ci_branch", target.replay[-1])
    set_output("ci_sha", tips[target.replay[-1]])
    rows = "\n".join(f"| `{b}` | `{s[:12]}` |" for b, s in tips.items())
    if not dev_tip:
        verdict = f"{name} does not exist yet: it will be created."
    elif built is None:
        verdict = f"{name} has no rename commit from the sync: it will be regenerated."
    elif same:
        verdict = "Nothing moved." + (" Forced: regenerating anyway." if args.force else "")
    else:
        verdict = f"Inputs moved since {name} was built: it will be regenerated."
    write_summary(f"### Detect: inputs of {name}\n{verdict}\n\n| Input | Tip |\n|---|---|\n"
                  f"| upstream {kind} `{target.upstream_ref}` | `{up[:12]}` |\n{rows}\n")
    return EXIT_OK


# ---------------------------------------------------------------------------
# regenerate
# ---------------------------------------------------------------------------


def _fetch_inputs(repo: WorkRepo, origin: Remote, upstream: Remote, full_ref: str,
                  branches: Sequence[str]) -> Tuple[str, List[Tuple[str, str]]]:
    refs = {b: f"refs/cosmyx/replay/{i}" for i, b in enumerate(branches)}
    repo.fetch(upstream, [f"+{full_ref}:{UPSTREAM_REF}"])
    repo.fetch_branches(origin, refs)
    # A tag ref may point to a tag object: the rename commit sits on its commit.
    up = repo.out(["rev-parse", f"{UPSTREAM_REF}^{{commit}}"])
    return up, [(b, repo.out(["rev-parse", refs[b]])) for b in branches]


# Builds of one target in one run: the first, then at most two rebuilds that follow its built targets file.
MAX_BUILDS = 3


def compute(repo: WorkRepo, origin: Remote, upstream: Remote, full_ref: str,
            target: targets_lib.Target) -> Tuple[regen.Result, str]:
    """Build the target, then follow its own built targets file: (result, upstream reference built on).

    The running targets file may be older than the one the replayed branches
    carry: a reviewed pull request may change the target's replay or its
    `upstream_ref` (the documented way to move a tag-pinned target). The target
    is built again from the built file until both agree, so the pushed tip
    always sits on the reference its own file names.
    """
    branches, ref = target.replay, target.upstream_ref
    for _ in range(MAX_BUILDS):
        up, tips = _fetch_inputs(repo, origin, upstream, full_ref, branches)
        result = regen.build(repo, up, tips)
        built = result.config.target(target.branch)
        if built is None or (built.replay == branches and built.upstream_ref == ref):
            return result, ref
        annotate("notice", f"The replayed branches change the replay or the upstream reference of "
                           f"{target.branch} in {targets_lib.CONFIG_PATH}; building again from it.")
        if built.upstream_ref != ref:
            full_ref, _kind, _sha = repo.upstream_ref(upstream, built.upstream_ref)
        branches, ref = built.replay, built.upstream_ref
    raise CosmyxCIError(f"{targets_lib.CONFIG_PATH} still changes after {MAX_BUILDS} builds; fix the entry of "
                        f"{target.branch} on the replayed branch so it names itself.")


def keep_local(repo: WorkRepo, sha: str, ref: str) -> None:
    """Copy the computed target into the repository the command runs from, as `ref`."""
    repo.git(["update-ref", KEEP_REF, sha])
    target = Path.cwd()
    git(["fetch", "-q", "--no-tags", "--no-write-fetch-head", str(repo.path), f"+{KEEP_REF}:{ref}"], cwd=target)


def _set_built_outputs(ref: str, upstream_sha: str, replay: Sequence[Tuple[str, str]]) -> None:
    """What the target is built on: the outputs every later step reads first (detect's only as a fallback)."""
    set_output("upstream_ref", ref)
    set_output("upstream_sha", upstream_sha)
    # The last replayed branch carries the CI files that win, the guard state among them.
    set_output("ci_branch", replay[-1][0])
    set_output("ci_sha", replay[-1][1])


def _report_regenerate_failure(args: argparse.Namespace, error: CosmyxCIError) -> None:
    """Outputs the notification reads; the sync opens no issue (decision 0254)."""
    problem = "sync-safety-refused" if error.exit_code == EXIT_SAFETY else "sync-replay-failed"
    set_output("problem", problem)
    set_output("notify_summary", f"{args.target} regeneration failed: {error}"[:300])


def _regenerate(args: argparse.Namespace) -> int:
    _config, target = load_target(args)
    name, previous = target.branch, target.previous
    origin, upstream = origin_remote(args.origin), Remote(args.upstream)
    with WorkRepo.create(args.work_dir) as repo:
        (full_ref, _kind, up), tips, old = remote_tips(repo, origin, upstream, target, target.replay)
        if not args.force and old and compare(dev_built_from(origin, name), up, tips):
            set_output("dev_sha", old)
            set_output("previous_sha", "")
            set_output("old_sha", old)
            set_output("pushed", "false")
            _set_built_outputs(target.upstream_ref, up, list(tips.items()))
            write_summary(f"### Regenerate: {name}\nSkipped: {name} `{old[:12]}` is already built "
                          "from these inputs.")
            return EXIT_OK
        if old:
            # The old tip is pushed again as the previous branch: its objects must be here.
            repo.fetch(origin, [f"+refs/heads/{name}:{DEV_REF}"])
        result, built_ref = compute(repo, origin, upstream, full_ref, target)
        if args.keep_local:
            keep_local(repo, result.dev_sha, args.keep_local)
        unchanged = result.dev_sha == old
        pushed = False
        if unchanged:
            action = "unchanged (same commit), nothing pushed"
        elif args.dry_run:
            action = "computed, not pushed (dry run)"
        else:
            refspecs = [f"{result.dev_sha}:refs/heads/{name}"]
            if old:
                refspecs.append(f"+{old}:refs/heads/{previous}")
            ok, message = repo.push(origin, refspecs, leases=[(f"refs/heads/{name}", old or "")])
            if not ok and "stale info" in message:
                raise CosmyxCIError(f"{name} moved on the repository during the run (lease refused); nothing "
                                    "was pushed. Start the sync again.")
            if not ok:
                raise CosmyxCIError(f"Pushing {name} failed; nothing was pushed (atomic push): {message}")
            action = f"pushed; {previous} = `{old[:12]}`" if old else f"pushed (first {name})"
            pushed = True

        def name_result() -> None:
            set_output("dev_sha", result.dev_sha)
            set_output("old_sha", old or "")
            set_output("pushed", "true" if pushed else "false")
            set_output("previous_sha", "" if unchanged or not old else old)
            _set_built_outputs(built_ref, result.upstream_sha, result.replay)

        if pushed:
            # Named before anything that can still fail: once the target moved, a later failure must not
            # leave the notification naming its old tip. Without a push they wait for a successful run.
            name_result()
        step = "writing the built targets file"
        try:
            if args.built_config and result.config.target(name) is not None:
                # The targets file the target was built with: the later steps of the run read it, not the
                # running one, which is older when a reviewed change moved the target's reference or replay.
                # Written only once the push succeeded (or in a dry run): a failed regeneration names nothing.
                text = repo.git(["show", f"{result.dev_sha}:{targets_lib.CONFIG_PATH}"]).stdout
                args.built_config.parent.mkdir(parents=True, exist_ok=True)
                args.built_config.write_bytes(text.encode("utf-8"))
                set_output("config", str(args.built_config))
            step = "writing the summary"
            rows = "\n".join(f"| `{b}` | `{s[:12]}` | {result.replayed[b]} |" for b, s in result.replay)
            write_summary(
                f"### Regenerate: {name}\n{name} `{result.dev_sha[:12]}` {action}.\n\n"
                f"Upstream `{built_ref}` `{result.upstream_sha[:12]}`, rename commit "
                f"`{result.rename_sha[:12]}`.\n\n"
                f"| Replayed branch | Tip | Commits |\n|---|---|---|\n{rows}\n"
                + (f"\nKept locally as `{args.keep_local}`.\n" if args.keep_local else "")
            )
        except Exception as error:  # any failure: a pushed target must still be named as moved
            if not pushed:
                raise
            raise CosmyxCIError(f"{name} moved to `{result.dev_sha[:12]}` (pushed), then {step} failed: "
                                f"{error}") from error
        if not pushed:
            name_result()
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


def _fix_text(conflict: branches_lib.Conflict, base: str) -> str:
    """How to rebase the branch by hand, as markdown."""
    stacked = (" Its parent pull request must be rebased and pushed first: the command rebases this branch "
               "onto the parent's new tip." if conflict.parent is not None and not conflict.manual else "")
    if conflict.manual:
        return ("Rebase it by hand"
                + (f":\n\n```sh\ngit fetch origin\n{conflict.command}\n```\n\n" if conflict.command else ". ")
                + "Keep only this pull request's own commits, resolve, then force-push with a lease. "
                f"Never use GitHub's \"Update branch\" on this pull request: it merges `{base}` into the branch, "
                "and the rebase test cannot read such a history.")
    if conflict.command:
        return (f"Rebase it by hand:\n\n```sh\ngit fetch origin\n{conflict.command}\n```\n\nresolve, then "
                f"force-push with a lease.{stacked}")
    return "Rebase it by hand once the cause above is gone."


def _conflict_comment(conflict: branches_lib.Conflict, base: str) -> str:
    head = (f"The Cosmyx upstream sync regenerated `{base}`; this branch does not rebase cleanly onto it "
            f"({conflict.reason}). The sync never changes the branch.")
    files = ""
    if not conflict.manual and (conflict.files or conflict.command):
        files = "\n\nFiles in conflict:" + ("".join(f"\n- `{f}`" for f in conflict.files) or "\n- (no file listed)")
    return f"{head}{files}\n\n{_fix_text(conflict, base)}\n\nRun: {run_url()}"


def _left_comment(why: str, base: str) -> str:
    """State of a pull request the rebase test left alone, for its existing comment."""
    if why == f"already on {base}" or why.startswith("no commit of its own"):
        state = f"this branch is up to date with `{base}`; nothing to rebase"
    else:
        state = f"this branch was not tested ({why})"
    return f"The Cosmyx upstream sync checked this pull request against `{base}`: {state}. Run: {run_url()}"


def cmd_branches(args: argparse.Namespace) -> int:
    if not args.repo:
        raise CosmyxCIError("--repo (or GITHUB_REPOSITORY) is required to list the pull requests",
                            exit_code=EXIT_USAGE)
    config, target = load_target(args)
    base = target.branch
    github = make_github(args.repo)
    origin = origin_remote(args.origin)
    with WorkRepo.create(args.work_dir, bare=False) as repo:
        # Every open PR: stacked ones target another PR's branch.
        pulls = github.open_pulls(None)
        outcome = branches_lib.test_pulls(repo, origin, pulls, args.repo, base, target.previous, config.replayed)
    clean = [p.number for p in outcome.clean]
    conflicts = [c.pull.number for c in outcome.conflicts]
    set_output("clean", json.dumps(clean))
    set_output("conflicts", json.dumps(conflicts))
    items = [{"kind": "pr", "id": str(c.pull.number), "url": c.pull.url,
              "details": {"head": c.pull.branch, "parent_pr": c.parent, "conflict_files": list(c.files),
                          "rebase_command": c.command}}
             for c in outcome.conflicts]
    set_output("notify_items", json.dumps(items))
    set_output("notify_summary", f"{len(conflicts)} pull request(s) to {base} do not rebase onto it")
    if outcome.skipped_reason:
        annotate("notice", f"Skipped: {outcome.skipped_reason}")
        write_summary(f"### Branches: rebase test onto {base}\nSkipped: {outcome.skipped_reason}.")
        return EXIT_OK

    lines = [f"### Branches: rebase test onto {base}", "", "Nothing is pushed: the sync only reports.", ""]
    lines += [f"- Clean #{p.number} `{p.branch}`" for p in outcome.clean]
    for c in outcome.conflicts:
        lines.append(f"- Conflict #{c.pull.number} `{c.pull.branch}`: {c.reason}"
                     + (f" ({', '.join(c.files)})" if c.files else ""))
        if c.command:
            lines.append(f"  `{c.command}`")
    lines += [f"- Left #{p.number} `{p.branch}`: {why}" for p, why in outcome.left]
    if len(lines) == 4:
        lines.append(f"No open pull request to {base}.")
    write_summary("\n".join(lines))

    if outcome.conflicts:
        annotate("warning", f"{len(conflicts)} pull request(s) to {base} do not rebase onto it: "
                            + ", ".join(f"#{n}" for n in conflicts))
    if args.dry_run:
        return EXIT_OK
    # One comment per pull request, updated in place on every run: never a duplicate, never stale. Only a
    # conflict creates one; every other pull request that already has one gets it updated to its state.
    writes = [(c.pull.number, _conflict_comment(c, base), True) for c in outcome.conflicts]
    writes += [(p.number, f"The Cosmyx upstream sync tested this branch against `{base}`: it now rebases "
                          f"cleanly onto it. Run: {run_url()}", False) for p in outcome.clean]
    writes += [(p.number, _left_comment(why, base), False) for p, why in outcome.left]
    for number, body, create in writes:
        try:
            github.upsert_marked_comment(number, CONFLICT_MARKER, body, create=create)
        except CosmyxCIError as gh_error:
            annotate("warning", f"Could not comment on #{number}: {gh_error}")
    return EXIT_OK


# ---------------------------------------------------------------------------
# releases
# ---------------------------------------------------------------------------


def _release_items(release) -> List[dict]:
    return [{"kind": "release", "id": release.tag, "url": release.url,
             "details": {"name": release.name, "published_at": release.published_at}}]


def cmd_releases(args: argparse.Namespace) -> int:
    """Report a newer stable upstream release on every run while one exists; the receiver deduplicates."""
    _config, target = load_target(args)
    name = target.branch
    # The reference the target was built on in this run wins over the running targets file.
    ref = args.upstream_ref or target.upstream_ref
    set_output("new_release", "false")
    if releases_lib.version(ref) is None:
        write_summary(f"### Releases: {name}\n{name} follows `{ref}`, not a release tag: nothing to check.")
        return EXIT_OK
    try:
        found = make_github(args.upstream_repo).releases(args.upstream_repo)
        newer = releases_lib.newer_than(ref, found)
    except CosmyxCIError as error:
        annotate("warning", f"Could not list the releases of {args.upstream_repo}: {error}")
        write_summary(f"### Releases: {name}\nCould not list the upstream releases; checked again next run.")
        return EXIT_OK
    if newer is None:
        write_summary(f"### Releases: {name}\nNo stable upstream release newer than `{ref}`.")
        return EXIT_OK
    set_output("new_release", "true")
    set_output("notify_items", json.dumps(_release_items(newer)))
    set_output("notify_summary", f"Upstream release {newer.tag} is available; {name} stays on "
                                 f"{ref}")
    annotate("notice", f"Upstream release {newer.tag} is newer than {ref} ({name}).")
    write_summary(f"### Releases: {name}\nUpstream release [`{newer.tag}`]({newer.url}) is newer than "
                  f"`{ref}`. To move {name}, open a pull request that sets its `upstream_ref` to "
                  f"`{newer.tag}` in `{targets_lib.CONFIG_PATH}`, with the twin CI branch adjusted to that tag."
                  + (" (Dry run: the notification says dry_run.)" if args.dry_run else ""))
    return EXIT_OK


# ---------------------------------------------------------------------------
# twin
# ---------------------------------------------------------------------------


def _since_rename_remote(repo: WorkRepo, origin: Remote, branch: str, ref: str) -> List[twins_lib.Record]:
    """CI commits of a branch on the fork (after its rename commit), fetched only as deep as needed."""
    for depth in DETECT_DEPTHS:
        repo.fetch(origin, [f"+refs/heads/{branch}:{ref}"], depth=depth)
        commits = twins_lib.since_rename(repo, ref, branch)
        if commits is not None:
            return commits
        if int(repo.out(["rev-list", "--count", "--first-parent", ref])) < depth:
            break
    raise CosmyxCIError(f"{branch} has no rename commit from the sync; it is not a CI branch.")


def cmd_twin(args: argparse.Namespace) -> int:
    """Report, once per run, the CI commits the target's twin has not replayed (twin-behind).

    A twin that cannot be compared (not on the fork, a merge commit or a commit
    with neither trailer on it, a fetch error) fails the step with problem
    `twin-behind`: the target's outcome notification carries it to n8n.
    """
    config, target = load_target(args)
    twin = target.replay[-1] if target.replay else ""
    found = twins_lib.source_of(config, twin)
    if found is None:
        set_output("behind", "false")
        write_summary(f"### Twin: {target.branch}\n{target.branch} replays no twin CI branch: nothing to check.")
        return EXIT_OK
    source = found[0]
    command = f"just -f scripts/cosmyx/ci/justfile twin-rebuild {twin}"
    try:
        with WorkRepo.create(args.work_dir) as repo:
            origin = origin_remote(args.origin)
            source_commits = _since_rename_remote(repo, origin, source, "refs/cosmyx/twin/source")
            twin_commits = _since_rename_remote(repo, origin, twin, "refs/cosmyx/twin/twin")
        # A commit the rebuild would refuse (a squash or a hand-made commit) is a broken twin.
        twins_lib.adaptations(twin_commits, twin)
    except CosmyxCIError as error:
        set_output("behind", "false")
        set_output("problem", "twin-behind")
        set_output("notify_summary", f"Could not compare {twin} with {source}; rebuild it with: {command}. "
                                     f"Reason: {error}"[:300])
        annotate("error", f"Could not compare {twin} with {source}: {error}")
        write_summary(f"### Twin: {target.branch}\nCould not compare `{twin}` with `{source}`: {error}\n\n"
                      f"Rebuild it with `{command}` and land it as `upstream-sync.md` (Twin CI branches) says.")
        return EXIT_FAILED
    behind = twins_lib.missing(source_commits, twin_commits)
    set_output("behind", "true" if behind else "false")
    if not behind:
        write_summary(f"### Twin: {target.branch}\n`{twin}` has replayed every CI commit of `{source}`.")
        return EXIT_OK
    repository = os.environ.get("GITHUB_REPOSITORY", "")
    items = []
    for sha, _parents, message in behind:
        item = {"kind": "commit", "id": sha}
        if repository:
            item["url"] = f"https://github.com/{repository}/commit/{sha}"
        items.append(item)
    count = f"{len(behind)} CI commit{'' if len(behind) == 1 else 's'}"
    set_output("notify_items", json.dumps(items))
    set_output("notify_summary", f"{twin} has not replayed {count} of {source}; rebuild it with: {command}")
    annotate("notice", f"{twin} is {count} behind {source}.")
    rows = "\n".join(f"| `{sha[:12]}` | {message.split(chr(10), 1)[0].replace('|', chr(92) + '|')} |"
                      for sha, _parents, message in behind)
    write_summary(f"### Twin: {target.branch}\n`{twin}` has not replayed these CI commits of `{source}`. "
                  f"Rebuild it locally with `{command}`, review it in a pull request, then land it with "
                  f"`git push --force-with-lease` (the pull request is closed, never merged).\n\n"
                  f"| Commit | Subject |\n|---|---|\n{rows}\n")
    return EXIT_OK


# ---------------------------------------------------------------------------
# outcome
# ---------------------------------------------------------------------------


def cmd_outcome(args: argparse.Namespace) -> int:
    raw = args.steps_json if args.steps_json is not None else os.environ.get("STEPS_JSON", "{}")
    try:
        steps = json.loads(raw or "{}")
    except json.JSONDecodeError as error:
        raise CosmyxCIError(f"--steps-json is not JSON: {error.msg}", exit_code=EXIT_USAGE) from None
    if not isinstance(steps, dict):
        raise CosmyxCIError("--steps-json must be a JSON object", exit_code=EXIT_USAGE)
    link = run_url()
    decided = outcome_lib.decide(steps, args.dry_run, "" if link == "(local run)" else link, args.target,
                                 args.upstream_ref)
    set_output("skip", "true" if decided["skip"] else "false")
    set_output("problem", decided["problem"])
    set_output("outcome", decided["outcome"])
    set_output("summary", decided["summary"][:300])
    set_output("items", json.dumps(decided["items"]))
    set_output("context", json.dumps(decided["context"]))
    write_summary(f"### Outcome: {args.target}\n{decided['outcome']}: {decided['summary']}"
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

    config = _Parser(add_help=False)
    config.add_argument("--config", type=Path, default=repo_root() / targets_lib.CONFIG_PATH,
                        help="sync targets (default: the checkout's .github/cosmyx/sync-targets.json)")

    target = _Parser(add_help=False)
    target.add_argument("--target", required=True, help="branch of the target, as named in the sync targets")

    base = _Parser(add_help=False)
    base.add_argument("--origin", help="path or URL of the fork (default: GITHUB_REPOSITORY with the sync token)")
    base.add_argument("--work-dir", type=Path, help="scratch repository to reuse (default: a temporary folder)")

    inputs = _Parser(add_help=False)
    inputs.add_argument("--upstream", default=UPSTREAM_URL, help="upstream repository URL or path")
    inputs.add_argument("--force", action="store_true", help="regenerate even when nothing moved")

    sub.add_parser("targets", parents=[config], help="list the targets for the workflow matrix")

    sub.add_parser("detect", parents=[config, target, base, inputs], help="tell whether a target must be rebuilt")

    r = sub.add_parser("regenerate", parents=[config, target, base, inputs], help="rebuild and push a target")
    r.add_argument("--dry-run", action="store_true", help="compute and check, push nothing")
    r.add_argument("--keep-local", metavar="REF", help="also store the computed branch as REF in the current "
                                                       "repository")
    r.add_argument("--built-config", type=Path, metavar="PATH",
                   help="write the targets file the target was built with to PATH (output `config`)")

    b = sub.add_parser("branches", parents=[config, target, base],
                       help="report the open pull requests that do not rebase onto a target")
    b.add_argument("--dry-run", action="store_true", help="test and report, comment on no pull request")
    b.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY"), help="owner/name of the pull requests")

    rel = sub.add_parser("releases", parents=[config, target],
                         help="report a stable upstream release newer than a pinned tag")
    rel.add_argument("--upstream-repo", default=UPSTREAM_REPO, help="owner/name of the upstream repository")
    # Accepted for symmetry with the other steps: the check changes nothing, and a dry run still
    # reports (and notifies) a newer release, with dry_run in the notification context.
    rel.add_argument("--dry-run", action="store_true", help="the run is a dry run; the check is the same")
    rel.add_argument("--upstream-ref", default="",
                     help="upstream reference the target is built on in this run (default: the targets file's)")

    sub.add_parser("twin", parents=[config, target, base],
                   help="report the CI commits a target's twin CI branch has not replayed")

    o = sub.add_parser("outcome", parents=[target], help="notification of a target from toJSON(steps)")
    o.add_argument("--steps-json", help="toJSON(steps) of the target job (default: $STEPS_JSON)")
    o.add_argument("--dry-run", action="store_true", help="the run was a dry run")
    o.add_argument("--upstream-ref", default="", help="upstream reference the target is built from")
    return parser


COMMANDS = {"targets": cmd_targets, "detect": cmd_detect, "regenerate": cmd_regenerate,
            "branches": cmd_branches, "releases": cmd_releases, "outcome": cmd_outcome,
            "twin": cmd_twin}


def main(argv: Optional[Sequence[str]] = None) -> int:
    def body() -> int:
        args = build_parser().parse_args(argv)
        return COMMANDS[args.command](args)

    return run_main(body)


if __name__ == "__main__":
    use_utf8_stdio()
    sys.exit(main())
