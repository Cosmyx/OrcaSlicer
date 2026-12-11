"""Cosmyx integration check: an integration branch at the DEV tip, and a dry run of every open PR's merge.

Usage:

    integration.py check --version VERSION [--dev-sha SHA] [--base DEV] [--order-ref BRANCH]
                         [--order-file PATH] [--dry-run] [--origin URL] [--repo OWNER/NAME] [--work-dir DIR]

`check` (decision 0255):

1. puts branch `integration/<VERSION>` at the DEV tip, pushed with a lease.
   An integration branch that holds commits DEV does not have is never moved:
   it is reported instead. With `--dry-run` nothing is pushed at all;
2. merges, in a scratch repository and in memory only (`git merge-tree`),
   (a) each open pull request whose base is DEV alone onto DEV, then (b) all of
   them one after the other in the order of the integration list
   (`scripts/cosmyx/integrate/branches.json`, read from the DEV tip, else from
   `--order-ref`), the pull requests it does not list last, by number. A pull
   request that conflicts is skipped and the next ones go on from the last
   clean state;
3. reports two lists, "merge directly without conflict" and "conflicts" (per
   pull request: title, branch, conflicting files, whether it conflicts alone
   or only after earlier pull requests, its stacked parent), in the run
   summary and as the `integration-report` notification items: one item per
   open pull request, an untested one included, bounded so the notification
   carries them all.

Nothing but the integration branch is ever pushed, and a conflict never fails
the run. Exit codes: 0 reported, 1 failed (the push was refused, a git or
GitHub error), 2 usage error. Details: wiki/cosmyx-ci/integration.md.
"""

from __future__ import annotations

import argparse
import json
import os
import posixpath
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))

import notify  # noqa: E402
from common import (  # noqa: E402
    BOT_EMAIL, BOT_NAME, EXIT_FAILED, EXIT_OK, EXIT_USAGE, CosmyxCIError, annotate, git, redact, run_main,
    set_output, write_summary,
)
from sync_lib import branches as branches_lib  # noqa: E402
from sync_lib.github import GitHub, PullRequest  # noqa: E402
from sync_lib.gitops import Remote, WorkRepo, origin_remote  # noqa: E402
from utf8_stdio import use_utf8_stdio  # noqa: E402

BRANCH_PREFIX = "integration/"
ORDER_PATH = "scripts/cosmyx/integrate/branches.json"
DEFAULT_ORDER_REF = "ci/cosmyx-integrate"
BASE_REF = "refs/cosmyx/base"
ORDER_REF = "refs/cosmyx/order"
EXISTING_REF = "refs/cosmyx/integration"
# Fixed identity and date: the in-memory merge commits depend on their inputs only.
MERGE_ENV = {"GIT_AUTHOR_NAME": BOT_NAME, "GIT_AUTHOR_EMAIL": BOT_EMAIL, "GIT_AUTHOR_DATE": "@0 +0000",
             "GIT_COMMITTER_NAME": BOT_NAME, "GIT_COMMITTER_EMAIL": BOT_EMAIL, "GIT_COMMITTER_DATE": "@0 +0000"}
MAX_TITLE = 200
# Share of the notification the items may take: the rest is left to the
# context and to the titles and authors notify.py looks up.
ITEMS_BUDGET = notify.MAX_PAYLOAD_BYTES // 2


def make_github(repo: str) -> GitHub:
    """Seam for the tests, which replace it with a fake."""
    return GitHub(repo)


# ---------------------------------------------------------------------------
# Integration branch
# ---------------------------------------------------------------------------


def branch_name(version: str) -> str:
    """`integration/<version>`; a version git refuses in a branch name is a usage error."""
    version = version.strip()
    if not version:
        raise CosmyxCIError("--version is empty: give the CosmoSlice version", exit_code=EXIT_USAGE)
    name = BRANCH_PREFIX + version
    valid = git(["check-ref-format", f"refs/heads/{name}"], check=False).returncode == 0
    if not valid or any(c.isspace() for c in version):
        raise CosmyxCIError(f"{name!r} is not a valid branch name; fix --version", exit_code=EXIT_USAGE)
    return name


@dataclass(frozen=True)
class BranchState:
    name: str
    # create, update, up-to-date, refused
    action: str
    old: Optional[str]
    # Commits of the existing branch that DEV does not have (refused only).
    extra: int = 0
    pushed: bool = False
    # Why the push was refused (lease), or None.
    error: Optional[str] = None

    def text(self, dev: str, dry_run: bool) -> str:
        short = dev[:12]
        if self.action == "refused":
            return (f"{self.name} not moved: it holds {self.extra} commit(s) that DEV does not have; "
                    "delete it or merge them into DEV first")
        if self.action == "up-to-date":
            return f"{self.name} already at DEV {short}"
        if self.error:
            return f"{self.name} not pushed: {self.error}"
        verb = {"create": "created", "update": "moved"}[self.action]
        if dry_run:
            return f"{self.name} would be {verb} at DEV {short} (dry run: nothing pushed)"
        return f"{self.name} {verb} at DEV {short}"


def plan_branch(repo: WorkRepo, origin: Remote, name: str, old: Optional[str], dev: str) -> BranchState:
    """What the integration branch needs: never a move that would lose a commit DEV does not have."""
    if old is None:
        return BranchState(name, "create", None)
    if old == dev:
        return BranchState(name, "up-to-date", old)
    repo.fetch(origin, [f"+refs/heads/{name}:{EXISTING_REF}"])
    extra = repo.out(["rev-list", "--count", EXISTING_REF, f"^{dev}"])
    if int(extra or "0"):
        return BranchState(name, "refused", old, extra=int(extra))
    return BranchState(name, "update", old)


def push_branch(repo: WorkRepo, origin: Remote, state: BranchState, dev: str) -> BranchState:
    """Push DEV's tip to the integration branch only, leased on the tip it was read at."""
    ref = f"refs/heads/{state.name}"
    ok, message = repo.push(origin, [f"{dev}:{ref}"], leases=[(ref, state.old or "")])
    if ok:
        return BranchState(state.name, state.action, state.old, pushed=True)
    return BranchState(state.name, state.action, state.old,
                       error="the push was refused (the branch moved during the run?): "
                             + " ".join(message.split())[:300])


# ---------------------------------------------------------------------------
# Merge order
# ---------------------------------------------------------------------------


def parse_order(text: str) -> List[dict]:
    """Rows of the integration list; CosmyxCIError when it is not one."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        raise CosmyxCIError(f"{ORDER_PATH} is not valid JSON: {error.msg}") from None
    rows = data.get("branches") if isinstance(data, dict) else None
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        raise CosmyxCIError(f"{ORDER_PATH} has no list of branches")
    return rows


def order_pulls(pulls: Sequence[PullRequest], rows: Sequence[dict]) -> Tuple[List[PullRequest], Set[int]]:
    """Pull requests in list order (by `pr` number, else by branch `name`), the others last by number.

    Returns the order and the numbers of the listed pull requests.
    """
    rank: Dict[Tuple[str, object], int] = {}
    for index, row in enumerate(rows):
        number = row.get("pr")
        if isinstance(number, int) and not isinstance(number, bool):
            rank.setdefault(("pr", number), index)
        if isinstance(row.get("name"), str):
            rank.setdefault(("name", row["name"]), index)

    def position(pull: PullRequest) -> Optional[int]:
        found = rank.get(("pr", pull.number))
        return found if found is not None else rank.get(("name", pull.branch))

    listed = {p.number for p in pulls if position(p) is not None}
    ordered = sorted(pulls, key=lambda p: (0, position(p), p.number) if p.number in listed else (1, 0, p.number))
    return ordered, listed


def read_order(repo: WorkRepo, origin: Remote, order_ref: str, order_file: Optional[Path]) -> Tuple[List[dict], str]:
    """(rows, where they come from). An unreadable list is a warning: the order falls back to numbers."""
    try:
        if order_file is not None:
            return parse_order(order_file.read_text(encoding="utf-8")), str(order_file)
        found = repo.git(["show", f"{BASE_REF}:{ORDER_PATH}"], check=False)
        if found.returncode == 0:
            return parse_order(found.stdout), f"DEV:{ORDER_PATH}"
        if order_ref and repo.remote_heads(origin, [order_ref])[order_ref]:
            repo.fetch(origin, [f"+refs/heads/{order_ref}:{ORDER_REF}"])
            found = repo.git(["show", f"{ORDER_REF}:{ORDER_PATH}"], check=False)
            if found.returncode == 0:
                return parse_order(found.stdout), f"{order_ref}:{ORDER_PATH}"
        problem = f"no {ORDER_PATH} on DEV" + (f" or {order_ref}" if order_ref else "")
    except (OSError, CosmyxCIError) as error:
        problem = str(getattr(error, "strerror", None) or error)
    annotate("warning", f"Integration list unavailable ({problem}); every pull request is merged by number.")
    return [], f"none ({problem})"


# ---------------------------------------------------------------------------
# Merge test
# ---------------------------------------------------------------------------


@dataclass
class PullResult:
    pull: PullRequest
    # Open pull request this one is stacked on (its head is the nearest ancestor), or None.
    parent: Optional[int] = None
    alone_files: Tuple[str, ...] = ()
    alone_clean: bool = True
    stack_files: Tuple[str, ...] = ()
    stack_clean: bool = True
    # Earlier pull requests of the stack order its cumulative merge conflicts with.
    conflicts_with: Tuple[int, ...] = ()
    # True when no earlier pull request could be tied to the conflict, so
    # conflicts_with is every one merged before, not a known culprit.
    approximate: bool = False
    # git could not merge it at all (unrelated history, ...).
    error: Optional[str] = None
    # Why it was not tested at all (its head could not be fetched), or None.
    untested: Optional[str] = None

    @property
    def mergeable(self) -> Optional[bool]:
        """None when it was not tested."""
        if self.untested is not None:
            return None
        return self.alone_clean and self.stack_clean and self.error is None

    @property
    def conflict_files(self) -> Tuple[str, ...]:
        return self.alone_files if not self.alone_clean else self.stack_files


@dataclass
class Report:
    results: List[PullResult] = field(default_factory=list)
    # (pull request, why it was not tested)
    left: List[Tuple[PullRequest, str]] = field(default_factory=list)


@dataclass(frozen=True)
class Merged:
    """Result of one in-memory merge."""

    # Tree of the clean merge, or None.
    tree: Optional[str] = None
    # Files left in conflict.
    files: Tuple[str, ...] = ()
    # Every path git's conflict messages name: a rename conflict also names
    # the path the file came from, which the files above do not show.
    paths: Tuple[str, ...] = ()
    # git could not merge at all.
    error: Optional[str] = None


def _conflict_paths(messages: Sequence[str]) -> Set[str]:
    """Paths named by the conflict messages of `-z` output: <count> NUL <path>... NUL <type> NUL <message> NUL.

    Only messages whose type field starts with CONFLICT count; informational
    ones (Auto-merging, ...) name files that merged cleanly.
    """
    paths: Set[str] = set()
    index = 0
    while index < len(messages) and messages[index]:
        try:
            count = int(messages[index])
        except ValueError:
            break
        kind = messages[index + 1 + count] if index + 1 + count < len(messages) else ""
        if kind.startswith("CONFLICT"):
            paths.update(p for p in messages[index + 1:index + 1 + count] if p)
        index += count + 3
    return paths


def merge(repo: WorkRepo, ours: str, theirs: str) -> Merged:
    """In-memory merge of `theirs` onto `ours` (git merge-tree, nothing written to a branch).

    The scratch repository is bare, so git would read no .gitattributes: attr.tree
    makes the merge use the target's (merge=union on appended files, decision 0261).
    """
    done = repo.git(["-c", f"attr.tree={ours}", "merge-tree", "--write-tree", "-z", "--name-only", ours, theirs],
                    check=False)
    parts = done.stdout.split("\0")
    if done.returncode == 0:
        return Merged(tree=parts[0].strip())
    if done.returncode == 1:
        # <tree> NUL <conflicted file> NUL ... NUL NUL <messages>
        end = parts.index("", 1) if "" in parts[1:] else len(parts)
        files = {p for p in parts[1:end] if p}
        return Merged(files=tuple(sorted(files)), paths=tuple(sorted(files | _conflict_paths(parts[end + 1:]))))
    return Merged(error=" ".join(redact(done.stderr or done.stdout).split())[:300] or f"exit {done.returncode}")


def fetch_pulls(repo: WorkRepo, origin: Remote, pulls: Sequence[PullRequest]) -> Dict[int, str]:
    """Head of each pull request from its `refs/pull/<n>/head` (fork pull requests included)."""
    specs = {p.number: f"+refs/pull/{p.number}/head:refs/cosmyx/pr/{p.number}" for p in pulls}
    if specs and repo.git(["fetch", "-q", "--no-tags", "--no-write-fetch-head", origin.url, *specs.values()],
                          check=False, env=origin.env).returncode != 0:
        for spec in specs.values():
            repo.git(["fetch", "-q", "--no-tags", "--no-write-fetch-head", origin.url, spec],
                     check=False, env=origin.env)
    heads = {}
    for pull in pulls:
        sha = repo.rev(f"refs/cosmyx/pr/{pull.number}")
        if sha:
            heads[pull.number] = sha
    return heads


def try_merges(repo: WorkRepo, dev: str, ordered: Sequence[PullRequest], heads: Dict[int, str]) -> Report:
    """Merge each pull request alone onto `dev`, then all of them cumulatively in `ordered` order."""
    report = Report()
    tested = [p for p in ordered if p.number in heads]
    report.left = [(p, "its head could not be fetched") for p in ordered if p.number not in heads]
    infos = {p.number: branches_lib.DevBase(None, None, frozenset(
        repo.out(["rev-list", heads[p.number], f"^{dev}"]).split())) for p in tested}
    parents = branches_lib.find_parents({n: heads[n] for n in infos}, infos)
    changed: Dict[int, Set[str]] = {}
    removed: Dict[int, Set[str]] = {}

    def diff_of(number: int) -> None:
        # Without rename detection a rename lists both its old (removed) and its new path.
        if number in changed:
            return
        out = repo.git(["diff", "--name-status", "--no-renames", "-z", f"{dev}...{heads[number]}"]).stdout
        fields = out.split("\0")
        changed[number], removed[number] = set(), set()
        for status, path in zip(fields[0::2], fields[1::2]):
            if path:
                changed[number].add(path)
                if status.startswith("D"):
                    removed[number].add(path)

    def files_of(number: int) -> Set[str]:
        diff_of(number)
        return changed[number]

    def removed_under(number: int, folder: str) -> bool:
        diff_of(number)
        return any(path.startswith(folder + "/") for path in removed[number])

    def by_directory(paths: Set[str]) -> List[int]:
        # A directory rename conflict names paths no pull request touched:
        # blame the ones that removed (renamed away) entries of the nearest
        # parent directory. "Nearest" is taken across all the named paths:
        # only the deepest folder level where some pull request removed
        # entries counts, so a cleanup higher up is not blamed.
        best_depth, culprits = 0, set()  # type: int, Set[int]
        for path in paths:
            folder = posixpath.dirname(path)
            while folder:
                depth = folder.count("/") + 1
                if depth < best_depth:
                    break
                found = {n for n in merged if removed_under(n, folder)}
                if found:
                    if depth > best_depth:
                        best_depth, culprits = depth, set()
                    culprits |= found
                    break
                folder = posixpath.dirname(folder)
        return [n for n in merged if n in culprits]

    state = dev
    merged: List[int] = []
    for pull in tested:
        head = heads[pull.number]
        parent = parents.get(pull.number)
        result = PullResult(pull, parent if isinstance(parent, int) else None)
        report.results.append(result)
        alone = merge(repo, dev, head)
        if alone.error:
            result.error, result.alone_clean, result.stack_clean = alone.error, False, False
            continue
        result.alone_clean, result.alone_files = not alone.files, alone.files
        stacked = merge(repo, state, head)
        if stacked.tree is None:
            result.stack_clean, result.stack_files = False, stacked.files
            if result.alone_clean:
                # A rename conflict sits at the new path; the pull request that
                # caused it may only have touched the old one.
                touched = [n for n in merged if files_of(n) & set(stacked.paths)] or by_directory(set(stacked.paths))
                # Never an empty list: an empty one means "conflicts with DEV itself".
                result.conflicts_with = tuple(touched or merged)
                result.approximate = not touched
                if stacked.error:
                    result.error = stacked.error
            continue
        state = repo.out(["commit-tree", stacked.tree, "-p", state, "-p", head, "-m",
                          f"Merge pull request #{pull.number}"], env=MERGE_ENV)
        merged.append(pull.number)
    return report


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------


def _title(pull: PullRequest) -> str:
    text = " ".join((pull.title or "(no title)").split())
    return text if len(text) <= MAX_TITLE else text[: MAX_TITLE - 1] + "\u2026"


def _code(text: str) -> str:
    return "`" + text.replace("`", "'") + "`"


def describe(result: PullResult) -> str:
    """One markdown line for the run summary."""
    pull = result.pull
    line = f"- #{pull.number} {_title(pull)} ({_code(pull.branch)})"
    if result.error:
        line += f": git could not merge it ({result.error})"
    elif not result.alone_clean:
        line += ": conflicts alone with DEV in " + (", ".join(_code(f) for f in result.alone_files) or "(no file)")
    elif not result.stack_clean:
        line += (": merges alone, conflicts only after " + ", ".join(f"#{n}" for n in result.conflicts_with)
                 + (" (approximate: no culprit found, every one merged before)" if result.approximate else "")
                 + " in " + (", ".join(_code(f) for f in result.stack_files) or "(no file)"))
    if result.parent is not None:
        line += f"; stacked on #{result.parent}"
    return line


def _bounded(files: Sequence[str], limit: int) -> List[str]:
    """At most `limit` files, then a "+N more" marker for the rest."""
    if len(files) <= limit:
        return list(files)
    return list(files[:limit]) + [f"+{len(files) - limit} more"]


def notify_items(report: Report) -> List[dict]:
    """One `pr` item per open pull request, the untested ones last, within ITEMS_BUDGET bytes.

    The conflict file lists are cut (with a "+N more" marker) until the items
    fit: notify.py would otherwise drop whole items, and every pull request
    must stay in the notification.
    """
    results = report.results + [PullResult(p, untested=why) for p, why in report.left]
    items: List[dict] = []
    for limit in range(notify.MAX_LIST - 1, -1, -1):
        items = []
        for r in results:
            details = {"head": r.pull.branch, "parent_pr": r.parent, "mergeable": r.mergeable,
                       "conflict_files": _bounded(r.conflict_files, limit), "conflicts_with": list(r.conflicts_with)}
            if r.untested is not None:
                details["reason"] = r.untested
            if r.approximate:
                details["attribution"] = "approximate"
            items.append({"kind": "pr", "id": str(r.pull.number), "url": r.pull.url, "details": details})
        if len(json.dumps(items).encode("utf-8")) <= ITEMS_BUDGET:
            break
    return items


def summary_markdown(report: Report, branch: BranchState, dev: str, dry_run: bool, order_source: str,
                     listed: int) -> str:
    clean = [r for r in report.results if r.mergeable]
    conflicts = [r for r in report.results if not r.mergeable]
    lines = [f"### Integration check: {branch.name}", "",
             f"- DEV: `{dev}`", f"- Branch: {branch.text(dev, dry_run)}",
             f"- Merge order: {order_source} ({listed} listed), then the others by number",
             "- Merges are tested in memory only: nothing is merged or pushed besides the integration branch.",
             "", f"#### Merge directly without conflict ({len(clean)})", ""]
    lines += [describe(r) for r in clean] or ["None."]
    lines += ["", f"#### Conflicts ({len(conflicts)})", ""]
    lines += [describe(r) for r in conflicts] or ["None."]
    if report.left:
        lines += ["", f"#### Not tested ({len(report.left)})", ""]
        lines += [f"- #{p.number} {_title(p)} ({_code(p.branch)}): {why}" for p, why in report.left]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Command
# ---------------------------------------------------------------------------


def cmd_check(args: argparse.Namespace) -> int:
    name = branch_name(args.version)
    if not args.repo:
        raise CosmyxCIError("--repo (or GITHUB_REPOSITORY) is required to list the pull requests",
                            exit_code=EXIT_USAGE)
    origin = origin_remote(args.origin)
    with WorkRepo.create(args.work_dir) as repo:
        heads = repo.remote_heads(origin, [args.base, name])
        dev = heads[args.base]
        if dev is None:
            raise CosmyxCIError(f"{args.base} does not exist on the repository")
        if args.dev_sha and args.dev_sha != dev:
            raise CosmyxCIError(f"{args.base} moved since the version was computed ({args.dev_sha[:12]} -> "
                                f"{dev[:12]}); run the check again")
        repo.fetch_branches(origin, {args.base: BASE_REF})
        branch = plan_branch(repo, origin, name, heads[name], dev)
        if not args.dry_run and branch.action in ("create", "update"):
            branch = push_branch(repo, origin, branch, dev)

        pulls = make_github(args.repo).open_pulls(args.base)
        rows, source = read_order(repo, origin, args.order_ref, args.order_file)
        ordered, listed = order_pulls(pulls, rows)
        report = try_merges(repo, dev, ordered, fetch_pulls(repo, origin, ordered))

    clean = sum(r.mergeable for r in report.results)
    conflicts = len(report.results) - clean
    set_output("branch", name)
    set_output("dev_sha", dev)
    set_output("mergeable", json.dumps([r.pull.number for r in report.results if r.mergeable]))
    set_output("conflicts", json.dumps([r.pull.number for r in report.results if not r.mergeable]))
    notify.write_outputs(notify_items(report),
                         f"{name}: {clean} pull request(s) merge without conflict, {conflicts} in conflict, "
                         f"{len(report.left)} not tested; {branch.text(dev, args.dry_run)}")
    set_output("notify_context", json.dumps({"dry_run": bool(args.dry_run), "version": args.version.strip(),
                                             "dev_sha": dev, "target": name, "parent_branch": args.base}))
    write_summary(summary_markdown(report, branch, dev, args.dry_run, source, len(listed)))
    if conflicts:
        annotate("notice", f"{conflicts} pull request(s) to {args.base} do not merge cleanly (see the summary)")
    if branch.action == "refused":
        annotate("warning", branch.text(dev, args.dry_run))
    if branch.error:
        annotate("error", branch.text(dev, args.dry_run))
        return EXIT_FAILED
    return EXIT_OK


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # type: ignore[override]
        self.print_usage(sys.stderr)
        raise CosmyxCIError(f"usage: {message}", exit_code=EXIT_USAGE)


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="integration.py", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True, parser_class=_Parser)
    c = sub.add_parser("check", help="integration branch at the DEV tip and a dry run of every open PR's merge")
    c.add_argument("--version", required=True, help="CosmoSlice version: the branch is integration/<version>")
    c.add_argument("--dev-sha", default="", help="DEV tip the version was computed on; refuse if DEV moved since")
    c.add_argument("--base", default="DEV", help="branch the pull requests target (default: DEV)")
    c.add_argument("--order-ref", default=DEFAULT_ORDER_REF,
                   help=f"branch holding {ORDER_PATH} when DEV has none (default: {DEFAULT_ORDER_REF})")
    c.add_argument("--order-file", type=Path, help="read the integration list from this file instead")
    c.add_argument("--dry-run", action="store_true", help="push nothing, the integration branch included")
    c.add_argument("--origin", help="path or URL of the fork (default: GITHUB_REPOSITORY with the sync token)")
    c.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY"), help="owner/name of the pull requests")
    c.add_argument("--work-dir", type=Path, help="scratch repository to reuse (default: a temporary folder)")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    def body() -> int:
        args = build_parser().parse_args(argv)
        return cmd_check(args)

    return run_main(body)


if __name__ == "__main__":
    use_utf8_stdio()
    sys.exit(main())
