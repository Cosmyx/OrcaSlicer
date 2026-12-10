"""Rebuild a twin CI branch locally from its source CI branch (decision 0254).

Usage:

    twin.py rebuild <twin-branch> [--source-ref REF] [--twin-ref REF] [--upstream REF]
                    [--into BRANCH] [--config PATH] [--dry-run]

A twin (`ci/cosmyx-dev`) is its target's upstream reference (`v2.5.3`) -> the
sync's rename commit -> every CI commit of its source branch (`ci/cosmyx`, the
target's `twin_of` in the targets file), replayed with the sync's own replay
code -> the twin's adaptation commits (every other commit of the twin),
re-applied unchanged on top (sync_lib/twins.py).

Everything is computed in a scratch repository that borrows this one's
objects. The result is checked the way the sync would build the target from
it, then written to the local branch `--into` (default: the twin itself; a
worktree holding it must be clean and is moved with `git reset --keep`).
Nothing is ever pushed: the Cosmyx DEV workflow (dev.yml) runs this same
rebuild, pushes the twin with a lease and rebuilds DEV from it; run it here
to check a twin before dispatching. When an adaptation no longer applies, the
commits rebuilt so far go to the branch `twin-rebuild/<twin>` and the
command stops (exit 1), naming the files and the commands that finish the job
by hand; in a workflow its outputs carry problem `twin-conflict` with the
files.
Details: wiki/cosmyx-ci/upstream-sync.md, "Twin CI branches".
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Dict, Optional, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import (  # noqa: E402
    EXIT_FAILED, EXIT_OK, EXIT_USAGE, CosmyxCIError, git, repo_root, run_main, set_output,
)
import notify  # noqa: E402
from sync_lib import regenerate as regen  # noqa: E402
from sync_lib import targets as targets_lib  # noqa: E402
from sync_lib import twins  # noqa: E402
from sync_lib.gitops import WorkRepo  # noqa: E402
from utf8_stdio import use_utf8_stdio  # noqa: E402

RESULT_REF = "refs/cosmyx/twin-rebuild"


def _usage(message: str) -> CosmyxCIError:
    return CosmyxCIError(message, exit_code=EXIT_USAGE)


def _rev(repo: Path, ref: str) -> Optional[str]:
    done = git(["rev-parse", "-q", "--verify", f"{ref}^{{commit}}"], cwd=repo, check=False)
    return done.stdout.strip() if done.returncode == 0 else None


def _require(repo: Path, ref: str, hint: str) -> str:
    sha = _rev(repo, ref)
    if sha is None:
        raise _usage(f"{ref} is not a commit of this repository. {hint}")
    return sha


def _worktrees(repo: Path) -> Dict[str, Path]:
    """{branch ref: worktree path} of every worktree with a branch checked out."""
    out = git(["worktree", "list", "--porcelain"], cwd=repo).stdout
    found: Dict[str, Path] = {}
    path: Optional[Path] = None
    for line in out.splitlines():
        if line.startswith("worktree "):
            path = Path(line[len("worktree "):])
        elif line.startswith("branch ") and path is not None:
            found[line[len("branch "):]] = path
    return found


def _install(repo: Path, scratch: WorkRepo, sha: str, branch: str) -> str:
    """Write `sha` to the local `branch`; the old tip (or "none") is returned and stays in the reflog."""
    scratch.git(["update-ref", RESULT_REF, sha])
    git(["fetch", "-q", "--no-tags", "--no-write-fetch-head", str(scratch.path), f"+{RESULT_REF}:{RESULT_REF}"],
        cwd=repo)
    ref = f"refs/heads/{branch}"
    old = _rev(repo, ref) or "none"
    holder = _worktrees(repo).get(ref)
    try:
        if holder is not None:
            dirty = git(["status", "--porcelain", "--untracked-files=no"], cwd=holder).stdout.strip()
            if dirty:
                raise CosmyxCIError(f"{branch} is checked out in {holder} with uncommitted changes; commit or "
                                    "drop them, then run the rebuild again.")
            git(["reset", "-q", "--keep", sha], cwd=holder)
        else:
            git(["update-ref", "-m", "twin-rebuild", ref, sha], cwd=repo)
    finally:
        git(["update-ref", "-d", RESULT_REF], cwd=repo, check=False)
    return old


def cmd_rebuild(args: argparse.Namespace) -> int:
    repo = Path.cwd()
    try:
        config = targets_lib.parse(args.config.read_text(encoding="utf-8"))
    except OSError as error:
        raise _usage(f"cannot read {args.config}: {error.strerror}") from None
    found = twins.source_of(config, args.twin)
    if found is None:
        raise _usage(f"{args.twin} is not a twin CI branch in {targets_lib.CONFIG_PATH}: no target replays it "
                     "last with its source named in twin_of.")
    source, target = found
    tag = target.upstream_ref
    default = tag if twins.is_full_sha(tag) else f"refs/tags/{tag}"
    upstream = _require(repo, args.upstream or default,
                        f"Fetch it first: git fetch https://github.com/OrcaSlicer/OrcaSlicer.git tag {tag}")
    source_tip = _require(repo, args.source_ref or f"refs/heads/{source}", f"Create or fetch {source} first.")
    twin_tip = _require(repo, args.twin_ref or f"refs/heads/{args.twin}", f"Create or fetch {args.twin} first.")
    into = args.into or args.twin
    objects = Path(git(["rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=repo).stdout.strip())

    with WorkRepo.create() as scratch:
        # The scratch repository reads this one's objects and writes its own.
        (scratch.path / "objects" / "info" / "alternates").write_text(f"{(objects / 'objects').as_posix()}\n",
                                                                      encoding="utf-8")
        result = twins.rebuild(scratch, upstream, (source, source_tip), (args.twin, twin_tip))
        if isinstance(result, twins.Conflict):
            _conflict_outputs(args.twin, result)
            partial = f"twin-rebuild/{args.twin}"
            if not args.dry_run:
                _install(repo, scratch, result.partial, partial)
            rest = " ".join(result.remaining)
            print(f"Conflict: the adaptation {result.commit[:12]} ({result.subject}) no longer applies on the "
                  f"rebuilt {args.twin}, in: {', '.join(result.files) or '(no file named)'}.")
            print(f"Rebuilt so far: {result.partial[:12]}"
                  + ("" if args.dry_run else f", on the local branch {partial}") + ". Nothing was pushed and "
                  f"{into} is unchanged. To finish by hand:")
            print(f"  git switch {partial}")
            print(f"  git cherry-pick {result.commit}   # resolve the files above")
            if rest:
                print(f"  git cherry-pick {rest}")
            print(f"  git branch -f {into} {partial}   # from a worktree holding {into}: git reset --keep {partial}")
            print(f"then review it with git range-diff, push it with a lease on the old tip "
                  f"(git push --force-with-lease={args.twin}:{twin_tip} origin {into}:{args.twin}) "
                  "and dispatch the Cosmyx DEV workflow.")
            raise CosmyxCIError(f"{args.twin}: adaptation {result.commit[:12]} conflicts; see the steps above.",
                                exit_code=EXIT_FAILED)
        # The sync must be able to build the target from the rebuilt twin.
        regen.build(scratch, upstream, [(args.twin, result.tip)])
        same_tree = scratch.out(["rev-parse", f"{result.tip}^{{tree}}"]) == \
            scratch.out(["rev-parse", f"{twin_tip}^{{tree}}"])
        old = None if args.dry_run else _install(repo, scratch, result.tip, into)

    set_output("tip", result.tip)
    set_output("old_tip", twin_tip)
    set_output("changed", "false" if result.tip == twin_tip else "true")
    print(f"{args.twin}: {tag} {upstream[:12]} + rename {result.rename[:12]} + {result.replayed} CI commits of "
          f"{source} {source_tip[:12]} + {len(result.adapted)} adaptations -> {result.tip[:12]}")
    for before, after in result.adapted:
        print(f"  adaptation {before[:12]} -> {after[:12]}")
    print("Same tree as before." if same_tree else "The tree changed.")
    if args.dry_run:
        print("Dry run: no branch changed.")
    else:
        print(f"{into}: {old if old == 'none' else old[:12]} -> {result.tip[:12]} (local only, nothing pushed)")
    if result.tip == twin_tip:
        print(f"{args.twin} is already this commit: nothing to land.")
    elif not args.dry_run:
        print(f"Review it with: git range-diff {upstream[:12]}..{twin_tip[:12]} {upstream[:12]}..{result.tip[:12]}")
        print(f"Nothing to push by hand: the Cosmyx DEV workflow rebuilds {args.twin} the same way, pushes it "
              f"with a lease and rebuilds {target.branch} from it.")
    return EXIT_OK


def _conflict_outputs(twin: str, conflict: "twins.Conflict") -> None:
    """Outputs of a conflicting adaptation, for the twin-conflict notification."""
    repository = os.environ.get("GITHUB_REPOSITORY", "")
    commit = {"kind": "commit", "id": conflict.commit}
    if repository:
        commit["url"] = f"https://github.com/{repository}/commit/{conflict.commit}"
    items = [commit] + [{"kind": "file", "id": name} for name in conflict.files]
    set_output("problem", "twin-conflict")
    # Items and summary go through files (notify.write_outputs): one item per file in conflict, and these
    # outputs also land in the STEPS_JSON the outcome step reads, which Linux caps at 128 KiB.
    notify.write_outputs(items, (f"{twin}: adaptation {conflict.commit[:12]} ({conflict.subject}) no longer "
                                 f"applies, in {', '.join(conflict.files) or '(no file named)'}; nothing was "
                                 "pushed")[:300])


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # type: ignore[override]
        self.print_usage(sys.stderr)
        raise CosmyxCIError(f"usage: {message}", exit_code=EXIT_USAGE)


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="twin.py", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True, parser_class=_Parser)
    r = sub.add_parser("rebuild", help="rebuild a twin CI branch from its source, locally")
    r.add_argument("twin", help="twin CI branch, as the sync targets file names it (e.g. ci/cosmyx-dev)")
    r.add_argument("--source-ref", help="commit to take the source's CI commits from (default: its local branch)")
    r.add_argument("--twin-ref", help="commit to take the adaptations from (default: the twin's local branch)")
    r.add_argument("--upstream", help="upstream commit to build on (default: the local tag, or the sha, the "
                                      "targets file names)")
    r.add_argument("--into", help="local branch to write the result to (default: the twin)")
    r.add_argument("--config", type=Path, default=repo_root() / targets_lib.CONFIG_PATH,
                   help="sync targets (default: this checkout's .github/cosmyx/sync-targets.json)")
    r.add_argument("--dry-run", action="store_true", help="rebuild and check, change no branch")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    def body() -> int:
        args = build_parser().parse_args(argv)
        return cmd_rebuild(args)

    return run_main(body)


if __name__ == "__main__":
    use_utf8_stdio()
    sys.exit(main())
