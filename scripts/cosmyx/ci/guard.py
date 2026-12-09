"""Guard the upstream files the Cosmyx CI copies.

Usage:

    guard.py check --upstream-ref REF [--state PATH] [--report PATH] [--issue]
    guard.py ack [FILE ...] [--upstream-ref REF] [--state PATH]

`.github/cosmyx/upstream-github.json` records, for each upstream file we copy,
the upstream blob our copies are up to date with, and the upstream commit and
`.github` tree last reviewed as a whole.

`check` compares that state with the upstream commit REF (already fetched):

- a copied file whose blob changed, or that upstream deleted or renamed, turns
  the guard red (exit 1); the report gives, per file, the upstream diff since
  the recorded blob and the Cosmyx copies concerned;
- any other change under upstream's `.github` since the reviewed tree is only
  listed (exit 0).

With `--issue` it keeps one GitHub issue in step: opened or updated while the
guard is red, closed when it is green again, with a link to the commit that
last changed the state file (the acknowledgement).

`ack` records the reviewed state: the current upstream blob of each named file
(every flagged file when none is named) and the reviewed commit and tree. A
file upstream renamed moves to its new path; a file upstream deleted leaves
the list, but only when it is named: `ack` with no file keeps a deleted
entry flagged, so a rename git cannot pair (edited below its 50% similarity)
never stops being watched by accident. A flagged file left unacknowledged keeps its own `reviewed_commit`,
from which its renames are detected. A name that is not tracked is a usage
error (exit 2).
"""

from __future__ import annotations

import argparse
import json
import os
import posixpath
import re
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import (  # noqa: E402
    EXIT_FAILED,
    EXIT_OK,
    EXIT_USAGE,
    CosmyxCIError,
    annotate,
    gh,
    git,
    repo_root,
    run_main,
    set_output,
    write_summary,
)
from utf8_stdio import use_utf8_stdio  # noqa: E402

STATE_RELPATH = ".github/cosmyx/upstream-github.json"
SCHEMA = 1
STATE_KEYS = {"schema", "upstream", "reviewed_commit", "reviewed_tree", "files"}
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
# \Z, not $: `$` also matches before a trailing newline.
HEX40 = re.compile(r"^[0-9a-f]{40}\Z")
# GitHub owner/name: both parts required, so a bare name cannot match any fork.
REPOSITORY = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+\Z")

ISSUE_LABEL = "cosmyx-ci"
ISSUE_TITLE = "Cosmyx upstream sync: upstream .github changed"
# GitHub refuses an issue body or comment longer than this.
ISSUE_BODY_LIMIT = 65536
# Room kept under the limit for the truncation note.
_TRUNCATION_MARGIN = 1024
# Other changes listed one by one before the list is cut.
MAX_OTHER_LISTED = 200

ACK_RECIPE = "just -f scripts/cosmyx/ci/justfile ack"


class UsageError(CosmyxCIError):
    def __init__(self, message: str) -> None:
        super().__init__(message, EXIT_USAGE)


# ---------------------------------------------------------------------------
# State file
# ---------------------------------------------------------------------------


def dump_state(state: dict[str, Any]) -> str:
    """Canonical form of the state file (decision 0243)."""
    return json.dumps(state, indent=2, sort_keys=True) + "\n"


def canonical_path(name: str) -> str:
    """The upstream path a user-given name stands for: `/` separators, no leading `./`."""
    return posixpath.normpath(name.replace("\\", "/"))


def is_canonical_key(name: str) -> bool:
    """A state key is spelled exactly as git names the upstream path."""
    return (bool(name) and not name.startswith("/") and "\\" not in name
            and posixpath.normpath(name) == name and ".." not in name.split("/"))


class _DuplicateKey(Exception):
    pass


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """json object hook: a repeated key would silently drop an entry, so refuse it."""
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise _DuplicateKey(key)
        result[key] = value
    return result


def load_state(path: Path) -> dict[str, Any]:
    """Read and validate the state file; any defect is a refusal (exit 1)."""
    def bad(reason: str) -> CosmyxCIError:
        return CosmyxCIError(f"{path} is malformed: {reason}; fix or restore it from git")

    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise CosmyxCIError(f"{path} does not exist: the guard needs its reviewed state") from None
    except UnicodeDecodeError:
        raise CosmyxCIError(f"{path} is not UTF-8 text: restore it from git") from None
    except OSError as error:
        raise CosmyxCIError(f"{path} cannot be read ({error.strerror}): pass the state file") from None
    try:
        state = json.loads(raw, object_pairs_hook=_unique_object)
    except json.JSONDecodeError as error:
        raise CosmyxCIError(
            f"{path} is not valid JSON (line {error.lineno}: {error.msg}): fix or restore it from git"
        ) from None
    except _DuplicateKey as error:
        raise bad(f"key {error.args[0]!r} appears more than once") from None

    if not isinstance(state, dict):
        raise bad("the top level must be an object")
    if set(state) != STATE_KEYS:
        raise bad(f"keys must be exactly {', '.join(sorted(STATE_KEYS))}")
    # bool is an int subclass and 1.0 == 1: only the integer 1 is schema 1.
    if type(state["schema"]) is not int or state["schema"] != SCHEMA:
        raise bad(f"schema must be {SCHEMA}")
    upstream = state["upstream"]
    if not (isinstance(upstream, dict) and set(upstream) == {"repository", "branch"}
            and all(isinstance(v, str) and v for v in upstream.values())):
        raise bad("upstream must be {repository, branch}")
    if not REPOSITORY.match(upstream["repository"]):
        raise bad("upstream.repository must be owner/name")
    for key in ("reviewed_commit", "reviewed_tree"):
        if not (isinstance(state[key], str) and HEX40.match(state[key])):
            raise bad(f"{key} must be a 40-character lowercase hex sha")
    files = state["files"]
    if not isinstance(files, dict):
        raise bad("files must be an object")
    for name, entry in files.items():
        if not is_canonical_key(name):
            raise bad(f"file key {name!r} must be a normalised repository-relative path with /")
        if not (isinstance(entry, dict) and set(entry) - {"reviewed_commit"} == {"blob", "copies"}):
            raise bad(f"{name} must be {{blob, copies}}, with an optional reviewed_commit")
        for key in ("blob", "reviewed_commit"):
            if key in entry and not (isinstance(entry[key], str) and HEX40.match(entry[key])):
                raise bad(f"{name}: {key} must be a 40-character lowercase hex sha")
        copies = entry["copies"]
        if not (isinstance(copies, list) and copies and all(isinstance(c, str) and c for c in copies)):
            raise bad(f"{name}: copies must be a non-empty list of paths")
    return state


# ---------------------------------------------------------------------------
# Git queries
# ---------------------------------------------------------------------------


def resolve_commit(ref: str, cwd: Path) -> str:
    if not ref or ref.startswith("-"):
        raise UsageError(f"--upstream-ref {ref!r} is not a git revision")
    done = git(["rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"], cwd=cwd, check=False)
    sha = done.stdout.strip()
    if done.returncode != 0 or not HEX40.match(sha):
        raise UsageError(
            f"--upstream-ref {ref} is not a commit in this clone: fetch upstream first "
            "or pass a full 40-character sha"
        )
    return sha


def object_type(spec: str, cwd: Path) -> str | None:
    done = git(["cat-file", "-t", spec], cwd=cwd, check=False)
    return done.stdout.strip() if done.returncode == 0 else None


def blob_at(commit: str, path: str, cwd: Path) -> str | None:
    """Blob sha of `path` at `commit`, or None when it is absent or not a file."""
    spec = f"{commit}:{path}"
    if object_type(spec, cwd) != "blob":
        return None
    return git(["rev-parse", spec], cwd=cwd).stdout.strip()


def github_tree(commit: str, cwd: Path) -> str:
    spec = f"{commit}:.github"
    if object_type(spec, cwd) != "tree":
        return EMPTY_TREE
    return git(["rev-parse", spec], cwd=cwd).stdout.strip()


def file_reviewed_commit(state: dict[str, Any], path: str) -> str:
    """The upstream commit at which a tracked file was last reviewed.

    Usually the state's reviewed commit. A partial `ack` moves that commit
    past changes it leaves unacknowledged, so the file keeps its own
    `reviewed_commit` until it is acked.
    """
    return state["files"][path].get("reviewed_commit", state["reviewed_commit"])


def _tree_of(entries: Sequence[tuple[str, str]], cwd: Path) -> str:
    """Write a tree holding `entries` (path, blob) through a throwaway index."""
    with tempfile.TemporaryDirectory() as tmp:
        env = {"GIT_INDEX_FILE": os.path.join(tmp, "index")}
        info = "".join(f"100644 {blob}\t{path}\0" for path, blob in entries)
        git(["update-index", "-z", "--index-info"], cwd=cwd, input_text=info, env=env)
        return git(["write-tree"], cwd=cwd, env=env).stdout.strip()


def find_rename(old_path: str, base: str, commit: str, cwd: Path) -> str | None:
    """New path of a file upstream renamed between `base` and `commit`, or None.

    git's rename detection runs between two trees built for the purpose: one
    holding only `old_path` as it was at `base`, one holding only the files
    added over the whole range. It pairs an exact rename, a rename with edits
    and a rename split over several commits (copy, then delete). A file that
    already existed at `base` is not an added file, so never a candidate. With
    a single source the comparison costs one pass over the added files, so the
    unlimited rename limit (-l0) is safe, and unrelated changes elsewhere in
    the repository (deletions, or more added files than git's default
    renameLimit) never decide whether the rename is seen.
    """
    if object_type(f"{base}^{{commit}}", cwd) != "commit":
        return None
    old_blob = blob_at(base, old_path, cwd)
    if old_blob is None:
        return None
    out = git(["diff-tree", "-r", "--no-renames", "--diff-filter=A", "-z", base, commit],
              cwd=cwd, check=False).stdout
    fields = out.split("\0")
    added = []
    # Raw records: ":<modes> <shas> A" then the path.
    for meta, path in zip(fields[0::2], fields[1::2]):
        parts = meta.split()
        # Only regular files: a submodule or symlink is never a renamed copy.
        if len(parts) == 5 and parts[1] in ("100644", "100755"):
            added.append((path, parts[3]))
    if not added:
        return None
    source = _tree_of([(old_path, old_blob)], cwd)
    destination = _tree_of(added, cwd)
    out = git(["diff-tree", "-r", "-M", "-l0", "--name-status", "-z", source, destination],
              cwd=cwd, check=False).stdout
    fields = out.split("\0")
    for index, status in enumerate(fields):
        if status.startswith("R") and index + 2 < len(fields) and fields[index + 1] == old_path:
            return fields[index + 2]
    return None


def changed_github_paths(reviewed_tree: str, commit: str, cwd: Path) -> list[str] | None:
    """Paths under upstream .github that differ from the reviewed tree, or None if unknown."""
    if object_type(reviewed_tree, cwd) != "tree":
        return None
    out = git(["diff-tree", "-r", "--name-only", "-z", reviewed_tree, github_tree(commit, cwd)], cwd=cwd).stdout
    return sorted(f".github/{p}" for p in out.split("\0") if p)


def blob_diff(old_blob: str, new_blob: str | None, cwd: Path) -> str | None:
    """Unified diff between two blobs, or None when the old blob is not in the clone."""
    if object_type(old_blob, cwd) != "blob":
        return None
    # A deleted file diffs against the empty blob, written on demand.
    new = new_blob or git(["hash-object", "-w", "--stdin"], cwd=cwd, input_text="").stdout.strip()
    out = git(["diff", "--no-color", "--no-ext-diff", old_blob, new], cwd=cwd, check=False)
    return out.stdout


# Upstream commits listed per file in the notification; one more is read so
# the notifier can tell the list was cut.
NOTIFY_COMMITS = 20


def upstream_commits(base: str, commit: str, paths: Sequence[str], base_url: str, cwd: Path,
                     limit: int = NOTIFY_COMMITS + 1) -> list[dict[str, str]] | None:
    """Upstream commits that touched `paths` since `base`, newest first; None when git cannot tell."""
    done = git(["log", f"--max-count={limit}", "--format=%H%x1f%an%x1f%s", f"{base}..{commit}", "--", *paths],
               cwd=cwd, check=False)
    if done.returncode != 0:
        return None
    commits = []
    for line in done.stdout.splitlines():
        sha, author, title = (line.split("\x1f") + ["", ""])[:3]
        if HEX40.match(sha):
            commits.append({"sha": sha, "title": title, "author": author, "url": f"{base_url}/commit/{sha}"})
    return commits


def lines_changed(diff: str | None) -> int | None:
    """Added plus removed lines of a unified diff; None when there is no diff."""
    if diff is None:
        return None
    return sum(1 for line in diff.splitlines()
               if line[:1] in "+-" and not line.startswith(("+++ ", "--- ")))


# ---------------------------------------------------------------------------
# Comparison
# ---------------------------------------------------------------------------


@dataclass
class CopiedChange:
    path: str
    old_blob: str
    new_blob: str | None
    copies: list[str]
    renamed_to: str | None = None
    # Blob at the new path of a renamed file: what the diff shows and ack records.
    renamed_blob: str | None = None

    @property
    def kind(self) -> str:
        if self.new_blob is not None:
            return "changed"
        return "renamed" if self.renamed_to else "deleted"


@dataclass
class GuardResult:
    upstream_commit: str
    reviewed_commit: str
    copied: list[CopiedChange] = field(default_factory=list)
    other: list[str] | None = field(default_factory=list)

    @property
    def red(self) -> bool:
        return bool(self.copied)


def compare(state: dict[str, Any], commit: str, cwd: Path) -> GuardResult:
    result = GuardResult(upstream_commit=commit, reviewed_commit=state["reviewed_commit"])
    for path in sorted(state["files"]):
        entry = state["files"][path]
        new_blob = blob_at(commit, path, cwd)
        if new_blob == entry["blob"]:
            continue
        change = CopiedChange(path, entry["blob"], new_blob, list(entry["copies"]))
        if new_blob is None:
            change.renamed_to = find_rename(path, file_reviewed_commit(state, path), commit, cwd)
            if change.renamed_to:
                change.renamed_blob = blob_at(commit, change.renamed_to, cwd)
        result.copied.append(change)
    other = changed_github_paths(state["reviewed_tree"], commit, cwd)
    result.other = None if other is None else [p for p in other if p not in state["files"]]
    return result


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------


def _fence(text: str) -> str:
    """A code fence longer than any backtick run in `text`."""
    longest = max((len(m) for m in re.findall(r"`+", text)), default=0)
    return "`" * max(3, longest + 1)


def upstream_url(state: dict[str, Any]) -> str:
    return f"https://github.com/{state['upstream']['repository']}"


def render_report(state: dict[str, Any], result: GuardResult, cwd: Path) -> str:
    base = upstream_url(state)
    commit = result.upstream_commit
    lines = [
        "### Guard: upstream .github",
        "",
        f"Upstream: [`{commit[:10]}`]({base}/commit/{commit}); "
        f"last reviewed: [`{result.reviewed_commit[:10]}`]({base}/commit/{result.reviewed_commit}).",
        "",
    ]
    if result.red:
        lines += [
            f"**{len(result.copied)} copied upstream file(s) changed.** Port what matters into the Cosmyx copies "
            f"on `ci/cosmyx`, then run `{ACK_RECIPE} <file>` (or `{ACK_RECIPE}` for all of them) and commit "
            "`.github/cosmyx/upstream-github.json` with the copy change. The next sync turns green and closes "
            "this issue.",
            "",
        ]
        for change in result.copied:
            heading = f"#### `{change.path}`: {change.kind}"
            if change.renamed_to:
                heading += f" to `{change.renamed_to}`"
            lines += [heading, "", "Cosmyx copies: " + ", ".join(f"`{c}`" for c in change.copies), ""]
            if change.kind == "deleted":
                lines += [
                    "A rename edited past git's 50% similarity also shows as a deletion, with the new path under "
                    f"the other changes below. `{ACK_RECIPE}` alone keeps this entry: run "
                    f"`{ACK_RECIPE} {change.path}` to stop tracking it.",
                    "",
                ]
            # A renamed file diffs against its new path, so the edits made with the rename show.
            diff = blob_diff(change.old_blob, change.new_blob or change.renamed_blob, cwd)
            if diff is None:
                lines += [
                    f"The recorded blob `{change.old_blob}` is not in this clone; see "
                    f"[the upstream history]({base}/commits/{commit}/{change.path}).",
                    "",
                ]
            elif diff.strip():
                fence = _fence(diff)
                lines += [f"{fence}diff", diff.rstrip("\n"), fence, ""]
    else:
        lines += ["Copied upstream files: unchanged.", ""]
    if result.other is None:
        lines += ["Other upstream `.github` changes: unknown (the reviewed tree is not in this clone).", ""]
    elif result.other:
        lines += [f"Other upstream `.github` changes since the last review ({len(result.other)}), listed only:", ""]
        lines += [f"- `{p}`" for p in result.other[:MAX_OTHER_LISTED]]
        if len(result.other) > MAX_OTHER_LISTED:
            lines.append(f"- and {len(result.other) - MAX_OTHER_LISTED} more")
        lines += ["", f"`{ACK_RECIPE}` with no file marks them as seen.", ""]
    else:
        lines += ["Other upstream `.github` changes: none.", ""]
    return "\n".join(lines).rstrip("\n") + "\n"


def truncate_body(body: str, compare_url: str, limit: int = ISSUE_BODY_LIMIT) -> str:
    """Cut a markdown body to fit GitHub's limit, closing an open fence."""
    if len(body) <= limit:
        return body
    cut = body[: limit - _TRUNCATION_MARGIN]
    cut = cut[: cut.rfind("\n") + 1] if "\n" in cut else cut
    fences = re.findall(r"^(`{3,})", cut, flags=re.MULTILINE)
    if len(fences) % 2 == 1:
        cut += fences[-1] + "\n"
    return cut + f"\n**Report truncated** to fit GitHub's limit; see [the full upstream comparison]({compare_url}).\n"


# ---------------------------------------------------------------------------
# Issue
# ---------------------------------------------------------------------------

GhRunner = Callable[[Sequence[str]], str]


def _gh_run(args: Sequence[str]) -> str:
    return gh(list(args)).stdout


def _gh_list(run: GhRunner, args: Sequence[str]) -> list[dict[str, Any]]:
    """A gh `--json` list answer; anything else (a warning, an error page) is a refusal."""
    out = run(args)
    try:
        items = json.loads(out or "[]")
    except json.JSONDecodeError:
        items = None
    if not (isinstance(items, list) and all(isinstance(i, dict) for i in items)):
        raise CosmyxCIError(f"gh {' '.join(args[:2])} did not answer a JSON list: {out[:200]!r}")
    return items


def find_issue(run: GhRunner) -> int | None:
    issues = _gh_list(run, ["issue", "list", "--state", "open", "--label", ISSUE_LABEL, "--limit", "100",
                            "--json", "number,title"])
    for issue in issues:
        if issue.get("title") == ISSUE_TITLE:
            number = issue.get("number")
            if type(number) is not int:
                raise CosmyxCIError(f"gh issue list gave an issue without a number: {issue!r}")
            return number
    return None


def _with_body_file(body: str, action: Callable[[str], None]) -> None:
    handle, name = tempfile.mkstemp(prefix="cosmyx-guard-", suffix=".md")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(body)
        action(name)
    finally:
        os.unlink(name)


def run_url() -> str:
    server = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    run_id = os.environ.get("GITHUB_RUN_ID", "")
    return f"{server}/{repo}/actions/runs/{run_id}" if repo and run_id else ""


def ack_commit(state_path: Path, cwd: Path) -> str | None:
    """The last commit that changed the state file (the acknowledgement)."""
    done = git(["log", "-1", "--format=%H", "--", str(state_path)], cwd=cwd, check=False)
    sha = done.stdout.strip()
    if not HEX40.match(sha):
        return None
    # In a shallow clone the boundary commit seems to add every file: it proves nothing.
    shallow = git(["rev-parse", "--git-path", "shallow"], cwd=cwd, check=False).stdout.strip()
    if shallow:
        try:
            boundary = (cwd / shallow).read_text(encoding="utf-8").split()
        except OSError:
            boundary = []
        if sha in boundary:
            return None
    return sha


def sync_issue(result: GuardResult, body: str, state_path: Path, cwd: Path, run: GhRunner = _gh_run) -> str:
    """Open, update or close the guard issue; returns what was done."""
    number = find_issue(run)
    link = run_url()
    if result.red:
        if number is None:
            if not _label_exists(run):
                run(["label", "create", ISSUE_LABEL, "--color", "B60205",
                     "--description", "Opened by the Cosmyx CI"])
            _with_body_file(body, lambda name: run(["issue", "create", "--title", ISSUE_TITLE,
                                                    "--label", ISSUE_LABEL, "--body-file", name]))
            return "opened"
        _with_body_file(body, lambda name: run(["issue", "edit", str(number), "--body-file", name]))
        note = f"Still red at upstream `{result.upstream_commit[:10]}`"
        run(["issue", "comment", str(number), "--body", note + (f": {link}" if link else ".")])
        return f"updated #{number}"
    if number is None:
        return "none"
    sha = ack_commit(state_path, cwd)
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    server = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
    ack = f"{server}/{repo}/commit/{sha}" if sha and repo else (sha or "unknown commit")
    comment = (f"The guard is green again at upstream `{result.upstream_commit[:10]}`. "
               f"Acknowledged in {ack}.")
    if link:
        comment += f" Run: {link}"
    run(["issue", "close", str(number), "--comment", comment])
    return f"closed #{number}"


def _label_exists(run: GhRunner) -> bool:
    labels = _gh_list(run, ["label", "list", "--search", ISSUE_LABEL, "--limit", "100", "--json", "name"])
    return any(label.get("name") == ISSUE_LABEL for label in labels)


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------


def _state_path(arg: str | None, cwd: Path) -> Path:
    return Path(arg) if arg else cwd / STATE_RELPATH


def cmd_check(args: argparse.Namespace, cwd: Path, run: GhRunner = _gh_run) -> int:
    state_path = _state_path(args.state, cwd)
    state = load_state(state_path)
    commit = resolve_commit(args.upstream_ref, cwd)
    result = compare(state, commit, cwd)
    compare_url = f"{upstream_url(state)}/compare/{state['reviewed_commit']}...{commit}"
    report = render_report(state, result, cwd)
    body = truncate_body(report, compare_url)
    if args.report:
        try:
            Path(args.report).write_text(report, encoding="utf-8", newline="\n")
        except OSError as error:
            raise UsageError(f"--report {args.report} cannot be written ({error.strerror})") from None

    copied = [c.path for c in result.copied]
    set_output("copied_changed", json.dumps(copied))
    set_output("other_changed", json.dumps(result.other or []))
    base = upstream_url(state)
    items = []
    for change in result.copied:
        paths = [change.path] + ([change.renamed_to] if change.renamed_to else [])
        details = {
            "upstream_commits": upstream_commits(file_reviewed_commit(state, change.path), commit, paths, base, cwd),
            "lines_changed": lines_changed(blob_diff(change.old_blob, change.new_blob or change.renamed_blob, cwd)),
        }
        items.append({"kind": "file", "id": change.path, "url": f"{base}/commits/{commit}/{change.path}",
                      "details": details})
    set_output("notify_items", json.dumps(items))
    set_output("notify_summary", f"{len(copied)} copied upstream file(s) changed at upstream {commit[:10]}"
               if copied else "")
    write_summary(body)
    if args.issue:
        write_summary(f"Issue: {sync_issue(result, body, state_path, cwd, run)}")
    if result.red:
        annotate("error", f"Upstream changed {len(copied)} file(s) we copy: {', '.join(copied)}. Port them, "
                 f"then run `{ACK_RECIPE}` on ci/cosmyx and commit the state file.", title="Cosmyx guard")
        return EXIT_FAILED
    return EXIT_OK


def default_upstream_ref(state: dict[str, Any], cwd: Path) -> str:
    """`<remote>/<branch>` of the local remote that points to the upstream repository."""
    wanted = state["upstream"]["repository"].lower().split("/")
    remotes = git(["remote", "-v"], cwd=cwd).stdout.splitlines()
    for line in remotes:
        parts = line.split()
        if len(parts) < 2:
            continue
        url = parts[1].lower().rstrip("/")
        if url.endswith(".git"):
            url = url[: -len(".git")]
        # owner/name must match whole: `https://host/owner/name` or `git@host:owner/name`.
        if re.split(r"[/:]", url)[-len(wanted):] == wanted:
            # The full remote-tracking ref: a local branch named `<remote>/<branch>` would shadow it.
            return f"refs/remotes/{parts[0]}/{state['upstream']['branch']}"
    raise UsageError(
        f"no git remote points to {state['upstream']['repository']}: add and fetch it, or pass --upstream-ref"
    )


def cmd_ack(args: argparse.Namespace, cwd: Path) -> int:
    state_path = _state_path(args.state, cwd)
    state = load_state(state_path)
    ref = args.upstream_ref or default_upstream_ref(state, cwd)
    commit = resolve_commit(ref, cwd)
    reviewed = state["reviewed_commit"]
    if commit != reviewed and object_type(f"{reviewed}^{{commit}}", cwd) == "commit" and git(
            ["merge-base", "--is-ancestor", commit, reviewed], cwd=cwd, check=False).returncode == 0:
        raise CosmyxCIError(f"upstream {commit} is older than the reviewed commit {reviewed}: "
                            "fetch upstream and ack against its current tip")
    files = state["files"]
    # Accept the spellings a shell completes on any OS (`.\a\b`, `./a/b`).
    named = [canonical_path(f) for f in args.files]
    unknown = [f for f, n in zip(args.files, named) if n not in files]
    if unknown:
        raise UsageError(f"not tracked in {STATE_RELPATH}: {', '.join(unknown)} "
                         f"(tracked: {', '.join(sorted(files))})")
    result = compare(state, commit, cwd)
    flagged = {c.path: c for c in result.copied}
    targets = list(dict.fromkeys(named)) if named else sorted(flagged)
    # A flagged file left unacked keeps the commit it was reviewed at: rename
    # detection runs from there, not from the new reviewed commit.
    for path in flagged.keys() - set(targets):
        files[path].setdefault("reviewed_commit", reviewed)
    for path in files.keys() - flagged.keys():
        files[path].pop("reviewed_commit", None)
    for path in targets:
        change = flagged.get(path)
        if change is None:
            print(f"{path}: unchanged upstream")
        elif change.new_blob is not None:
            files[path]["blob"] = change.new_blob
            files[path].pop("reviewed_commit", None)
            print(f"{path}: recorded {change.new_blob}")
        elif change.renamed_to:
            entry = files.pop(path)
            if change.renamed_to in files:
                raise CosmyxCIError(f"{path} was renamed to {change.renamed_to}, which is already tracked: "
                                    f"merge the two entries in {STATE_RELPATH} by hand")
            entry["blob"] = change.renamed_blob
            entry.pop("reviewed_commit", None)
            files[change.renamed_to] = entry
            print(f"{path}: renamed upstream, now tracked as {change.renamed_to}")
        elif path not in named:
            # Only an explicit name drops an entry: a rename edited below git's
            # similarity threshold also shows as a deletion.
            files[path].setdefault("reviewed_commit", reviewed)
            print(f"{path}: deleted upstream, still tracked: if it was renamed, update its entry by hand; "
                  f"to stop tracking it, run `{ACK_RECIPE} {path}`")
        else:
            files.pop(path)
            print(f"{path}: deleted upstream, no longer tracked (copies kept: {', '.join(change.copies)})")
    state["reviewed_commit"] = commit
    state["reviewed_tree"] = github_tree(commit, cwd)
    try:
        state_path.write_text(dump_state(state), encoding="utf-8", newline="\n")
    except OSError as error:
        raise CosmyxCIError(f"{state_path} cannot be written ({error.strerror})") from None
    print(f"Reviewed upstream {commit}. Commit {STATE_RELPATH} with the copy changes on ci/cosmyx.")
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="guard.py", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", help="compare upstream with the reviewed state")
    check.add_argument("--upstream-ref", required=True, help="upstream commit to compare (already fetched)")
    check.add_argument("--state", help=f"state file (default {STATE_RELPATH})")
    check.add_argument("--report", help="also write the markdown report to this file")
    check.add_argument("--issue", action="store_true", help="open, update or close the guard issue with gh")
    ack = sub.add_parser("ack", help="record reviewed upstream files")
    ack.add_argument("files", nargs="*", metavar="FILE", help="upstream paths to record (default: all flagged)")
    ack.add_argument("--upstream-ref", help="upstream commit (default: <upstream remote>/<branch>)")
    ack.add_argument("--state", help=f"state file (default {STATE_RELPATH})")
    return parser


def main(argv: Sequence[str] | None = None, cwd: Path | None = None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exit_:
        return EXIT_USAGE if exit_.code else EXIT_OK
    root = cwd or repo_root()

    def body() -> int:
        if args.command == "check":
            return cmd_check(args, root)
        return cmd_ack(args, root)

    return run_main(body)


if __name__ == "__main__":
    use_utf8_stdio()
    sys.exit(main())
