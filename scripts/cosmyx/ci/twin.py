"""Rebuild a twin CI branch locally from its source CI branch (decision 0254).

Usage:

    twin.py rebuild <twin-branch> [--source-ref REF] [--twin-ref REF] [--upstream REF]
                    [--into BRANCH] [--config PATH] [--dry-run]

A twin (`ci/cosmyx-2.5.3`) is its target's upstream tag -> the sync's rename
commit -> every CI commit of its source branch (`ci/cosmyx`), replayed with
the sync's own replay code -> the twin's adaptation commits, the ones marked
`Cosmyx-Twin-Adaptation: <twin>`, re-applied on top. The targets file names
the tag; the source is the branch another target replays whose name the twin
extends with the tag (sync_lib/twins.py).

Everything is computed in a scratch repository that borrows this one's
objects. The result is checked the way the sync would build the target from
it, then written to the local branch `--into` (default: the twin itself; a
worktree holding it must be clean and is moved with `git reset --keep`).
Nothing is ever pushed: the rebuilt twin is reviewed in a pull request that
is never merged, and lands with the `git push --force-with-lease` command the
rebuild prints, on the old tip. When an adaptation no longer applies, the
commits rebuilt so far go to the branch `twin-rebuild/<twin>` and the
command stops (exit 1), naming the files and the commands that finish the job
by hand.
Details: wiki/cosmyx-ci/upstream-sync.md, "Twin CI branches".
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Dict, Optional, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import EXIT_FAILED, EXIT_OK, EXIT_USAGE, CosmyxCIError, git, repo_root, run_main  # noqa: E402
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
                     "last under the name of a branch another target replays followed by its tag.")
    source, target = found
    tag = target.upstream_ref
    upstream = _require(repo, args.upstream or f"refs/tags/{tag}",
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
            print(f"  git cherry-pick {result.commit}   # resolve, keep the {twins.ADAPTATION} trailer")
            if rest:
                print(f"  git cherry-pick {rest}")
            print(f"  git branch -f {into} {partial}   # from a worktree holding {into}: git reset --keep {partial}")
            raise CosmyxCIError(f"{args.twin}: adaptation {result.commit[:12]} conflicts; see the steps above.",
                                exit_code=EXIT_FAILED)
        # The sync must be able to build the target from the rebuilt twin.
        regen.build(scratch, upstream, [(args.twin, result.tip)])
        same_tree = scratch.out(["rev-parse", f"{result.tip}^{{tree}}"]) == \
            scratch.out(["rev-parse", f"{twin_tip}^{{tree}}"])
        old = None if args.dry_run else _install(repo, scratch, result.tip, into)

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
        # Not a fast-forward of the old twin: every GitHub merge method would break it.
        print(f"To land it: open a pull request for review only, then, once approved, push it with a lease on "
              f"the old tip and close the pull request without merging it:")
        print(f"  git push --force-with-lease={args.twin}:{twin_tip} origin {result.tip}:{args.twin}")
    return EXIT_OK


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # type: ignore[override]
        self.print_usage(sys.stderr)
        raise CosmyxCIError(f"usage: {message}", exit_code=EXIT_USAGE)


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="twin.py", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True, parser_class=_Parser)
    r = sub.add_parser("rebuild", help="rebuild a twin CI branch from its source, locally")
    r.add_argument("twin", help="twin CI branch, as the sync targets file names it (e.g. ci/cosmyx-2.5.3)")
    r.add_argument("--source-ref", help="commit to take the source's CI commits from (default: its local branch)")
    r.add_argument("--twin-ref", help="commit to take the adaptations from (default: the twin's local branch)")
    r.add_argument("--upstream", help="commit of the twin's tag (default: the local tag the targets file names)")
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
