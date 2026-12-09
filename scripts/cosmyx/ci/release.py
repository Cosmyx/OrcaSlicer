"""Release mode of the Cosmyx build (decision 0251).

    release.py publisher --actor LOGIN --publishers LIST
    release.py plan    --ref REF [--date YYYYMMDD] [--write] [--push]
                       [--github-output PATH] [--remote origin] [--repo OWNER/NAME]
    release.py publish --tag TAG --assets-dir DIR --notes PATH --profile-version V
                       [--repo OWNER/NAME] [--dry-run]

`publisher` (build.yml `plan` job, first release step, dry runs included)
refuses any actor not listed in the repository variable RELEASE_PUBLISHER
(logins separated by commas); an unset or empty list refuses everyone.

`plan` (build.yml `plan` job, release mode) reads the version in the code
(`scripts/cosmyx/cosmyx_version.py`), refuses a development base, a version
already published or older than the newest published release, checks the
branding as the release build will, and renders the notes from CHANGELOG.md
since the newest published release (not draft, not prerelease; a tag left by
an abandoned run is never one).
`--write` writes the notes file; `--push` (implies `--write`) commits it on
the new branch `release/<version>_<YYYYMMDD>`, tags that commit `v<version>`
(annotated) and pushes both in one atomic push. Without `--push` it is a dry
run: nothing leaves the runner. A re-dispatch on the same base reuses the tag
and branch a failed run left; a tag on any other commit is refused, never
deleted. Outputs: display, version, tag, branch, base, notes, previous, ref
(the commit every later job checks out), reused.

`publish` (build.yml `publish` job) creates the draft release of the tag with
the 7 deliverables and the notes, the body ending with the profile version
marker `profiles.py` reads back. `--dry-run` checks and lists, publishes
nothing.
Outputs (not in a dry run): release_url, release_assets (JSON [{name, url}]).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Callable, Iterable, Mapping, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))

import profiles  # noqa: E402
from common import (  # noqa: E402
    EXIT_OK,
    CosmyxCIError,
    annotate,
    gh,
    git,
    repo_root,
    run_main,
    set_output,
    write_summary,
)
from release_lib import notes, plan, publish  # noqa: E402
from utf8_stdio import use_utf8_stdio  # noqa: E402

CHANGELOG = "CHANGELOG.md"
VERSION_SCRIPT = Path("scripts", "cosmyx", "cosmyx_version.py")
BRANDING_CLI = Path("scripts", "cosmyx", "branding", "cli.py")

GhRunner = Callable[[Sequence[str]], subprocess.CompletedProcess]
ScriptRunner = Callable[[Sequence[str], Mapping[str, str]], subprocess.CompletedProcess]


def _default_gh(args: Sequence[str]) -> subprocess.CompletedProcess:
    return gh(args, check=False)


def _default_script(args: Sequence[str], env: Mapping[str, str]) -> subprocess.CompletedProcess:
    return subprocess.run(list(args), capture_output=True, text=True, encoding="utf-8", errors="replace",
                          env=dict(env), check=False)


def _require(root: Path, relative: Path) -> Path:
    path = root / relative
    if not path.is_file():
        # Contract 1.3: a feature-owned script missing in release mode fails.
        raise plan.ReleaseError(f"release mode needs {relative.as_posix()}, which is not on this branch:"
                                " release from a branch that carries it (the integration branch)")
    return path


def display_version(root: Path, run: ScriptRunner) -> str:
    script = _require(root, VERSION_SCRIPT)
    result = run([sys.executable, str(script), "--root", str(root), "version"], dict(os.environ))
    if result.returncode != 0:
        raise plan.ReleaseError(f"{VERSION_SCRIPT.as_posix()} failed: {(result.stderr or result.stdout).strip()}")
    return result.stdout.strip()


def branding_gate(root: Path, branch: str, run: ScriptRunner, env: Mapping[str, str]) -> list[str]:
    """Run the branding check as the release build will (on the release ref); raise on any error.

    On a release ref the engine raises its release-level findings to errors
    and exits non-zero (decision 0251). Checking first means no tag is pushed
    for a release whose build would fail on branding.
    """
    cli = _require(root, BRANDING_CLI)
    result = run([sys.executable, str(cli), "--root", str(root), "check"],
                 {**env, "COSMYX_BRAND_REF": f"{plan.BRANCH_PREFIX}{branch}"})
    lines = [line for line in (result.stdout or "").splitlines() + (result.stderr or "").splitlines() if line.strip()]
    if result.returncode != 0:
        listed = "\n".join(f"    {line}" for line in lines)
        raise plan.ReleaseError(
            "the branding check fails on the release ref, so the release build would fail: fix the errors"
            " below in the branding tables, check again with `COSMYX_BRAND_REF=refs/heads/release/x just"
            f" brand-check`, then start the release again. No branch or tag was pushed.\n{listed}")
    return lines


def published_tags(repo: str, run: GhRunner) -> list[str]:
    result = run(["api", "--paginate", f"repos/{repo or '{owner}/{repo}'}/releases",
                  "--jq", ".[] | select((.draft or .prerelease) | not) | .tag_name"])
    if result.returncode != 0:
        raise plan.ReleaseError(f"cannot list the GitHub releases: {(result.stderr or '').strip()}")
    return [line.strip() for line in (result.stdout or "").splitlines() if line.strip()]


def current_ref(root: Path) -> str:
    result = git(["symbolic-ref", "-q", "HEAD"], cwd=root, check=False)
    if result.returncode != 0:
        raise plan.ReleaseError("HEAD is detached: pass --ref refs/heads/<branch>")
    return result.stdout.strip()


def fetch_tag(root: Path, remote: str, tag: str, depth: int) -> bool:
    fetched = git(["fetch", "--no-tags", f"--depth={depth}", remote, f"+refs/tags/{tag}:refs/tags/{tag}"],
                  cwd=root, check=False)
    return fetched.returncode == 0


def parent_of(root: Path, remote: str) -> Callable[[str, str], str | None]:
    """Base of the notes commit a remote tag points to (fetched with depth 2), else None.

    A notes commit has one parent and changes only the tag's notes file, as
    push_release makes it; any other commit on top of a base is not one.
    """

    def lookup(tag: str, commit: str) -> str | None:
        if not fetch_tag(root, remote, tag, 2):
            raise plan.ReleaseError(f"cannot fetch tag {tag} from {remote}")
        parents = git(["rev-list", "--parents", "-n", "1", commit], cwd=root, check=False)
        shas = parents.stdout.split() if parents.returncode == 0 else []
        if len(shas) != 2:
            return None
        changed = git(["diff-tree", "--no-commit-id", "--name-only", "-r", "--no-renames", shas[1], commit],
                      cwd=root, check=False)
        notes_path = f"{plan.NOTES_DIR}/{tag}.md"
        if changed.returncode != 0 or changed.stdout.splitlines() != [notes_path]:
            return None
        return shas[1]

    return lookup


def changelog_at(root: Path, remote: str, tag: str) -> str:
    """CHANGELOG.md of a release tag, fetching just that tag when it is not local."""
    shown = git(["show", f"refs/tags/{tag}:{CHANGELOG}"], cwd=root, check=False)
    if shown.returncode != 0:
        if not fetch_tag(root, remote, tag, 1):
            raise plan.ReleaseError(f"cannot fetch tag {tag} from {remote}")
        shown = git(["show", f"refs/tags/{tag}:{CHANGELOG}"], cwd=root, check=False)
    # A release made before the changelog existed: every entry is new.
    return shown.stdout if shown.returncode == 0 else ""


def write_lf(path: Path, text: str) -> None:
    # Path.write_text has no newline argument before Python 3.10.
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def write_outputs(path: str | None, values: Mapping[str, str]) -> None:
    if path:
        with open(path, "a", encoding="utf-8", newline="\n") as out:
            for key, value in values.items():
                out.write(f"{key}={value}\n")
    elif os.environ.get("GITHUB_OUTPUT"):
        for key, value in values.items():
            set_output(key, value)


def push_release(root: Path, remote: str, made: plan.Plan, base_sha: str) -> str:
    git(["checkout", "-q", "-b", made.branch], cwd=root)
    git(["add", "--", made.notes_path], cwd=root)
    git(["commit", "-q", "-m", f"docs(release): add the release notes of {plan.PRODUCT} {made.display}", "-m",
         f"Written by the release mode of Cosmyx build from {CHANGELOG}, base {made.base_branch} at {base_sha}"
         " (decision 0251)."], cwd=root)
    git(["tag", "-a", made.tag, "-m", f"{plan.PRODUCT} {made.display}"], cwd=root)
    # One atomic push: either both the branch and the tag exist, or neither does.
    git(["push", "--atomic", remote, f"refs/heads/{made.branch}:refs/heads/{made.branch}",
         f"refs/tags/{made.tag}:refs/tags/{made.tag}"], cwd=root)
    return git(["rev-parse", "HEAD"], cwd=root).stdout.strip()


def cmd_plan(args: argparse.Namespace, gh_run: GhRunner, script_run: ScriptRunner) -> int:
    root = args.root
    ref = args.ref or current_ref(root)
    today = (dt.datetime.strptime(args.date, "%Y%m%d").date() if args.date
             else dt.datetime.now(dt.timezone.utc).date())
    base_sha = git(["rev-parse", "HEAD"], cwd=root).stdout.strip()
    display = display_version(root, script_run)
    listed = git(["ls-remote", "--tags", "--heads", args.remote], cwd=root, check=False)
    if listed.returncode != 0:
        raise plan.ReleaseError(f"git ls-remote {args.remote} failed: {listed.stderr.strip()}")
    remote = plan.parse_ls_remote(listed.stdout)
    made = plan.make_plan(display, ref, remote, published_tags(args.repo, gh_run), today, base_sha,
                          parent_of(root, args.remote))
    previous = changelog_at(root, args.remote, made.previous_tag) if made.previous_tag else None
    current_path = root / CHANGELOG
    current = current_path.read_text(encoding="utf-8") if current_path.is_file() else ""
    entries = notes.new_entries(current, previous)
    text = notes.render(made.display, made.upstream, entries, made.previous_tag)
    if made.reuse_commit:
        committed = git(["show", f"{made.reuse_commit}:{made.notes_path}"], cwd=root, check=False)
        if committed.returncode == 0:
            text = committed.stdout
    branding = branding_gate(root, made.branch, script_run, dict(os.environ))
    print(f"Release {made.display}: tag {made.tag}, branch {made.branch}, from {made.base_branch}")
    print(f"Notes since {made.previous_tag or 'the start of the fork'}: {len(entries)} entries -> {made.notes_path}")
    print()
    print(text)
    if args.write or args.push:
        target = root / made.notes_path
        target.parent.mkdir(parents=True, exist_ok=True)
        write_lf(target, text)
    if made.reuse_commit:
        ref_sha, action = made.reuse_commit, f"Reused tag `{made.tag}` and branch `{made.branch}` of an earlier run"
    elif args.push:
        ref_sha, action = push_release(root, args.remote, made, base_sha), "Pushed the branch and the tag"
    else:
        ref_sha, action = base_sha, "Dry run: no branch or tag pushed"
    write_outputs(args.github_output, {
        "display": made.display, "version": made.version, "tag": made.tag, "branch": made.branch,
        "base": made.base_branch, "notes": made.notes_path, "previous": made.previous_tag or "",
        "ref": ref_sha, "reused": "true" if made.reuse_commit else "false",
    })
    write_summary("\n".join([
        f"### Plan: release {made.display}", "",
        f"- Base: `{made.base_branch}` at `{base_sha}`", f"- Branch: `{made.branch}`", f"- Tag: `{made.tag}`",
        f"- Build ref: `{ref_sha}`",
        f"- Notes: `{made.notes_path}`, {len(entries)} entries since {made.previous_tag or 'the start of the fork'}",
        f"- Branding check on the release ref: passed ({branding[-1] if branding else 'no output'})",
        f"- {action}.",
    ]))
    return EXIT_OK


def cmd_publisher(args: argparse.Namespace) -> int:
    actor = plan.check_publisher(args.actor, args.publishers)
    print(f"@{actor} may make a release")
    write_summary(f"- Release publisher: @{actor} is listed in RELEASE_PUBLISHER.")
    return EXIT_OK


def cmd_publish(args: argparse.Namespace, gh_run: GhRunner) -> int:
    plan.tag_display_version(args.tag)
    version = profiles.parse_version(args.profile_version, "--profile-version")
    notes_path = Path(args.notes)
    if not notes_path.is_file():
        raise plan.ReleaseError(f"notes file {notes_path} does not exist: the plan job writes it")
    body = publish.release_body(notes_path.read_text(encoding="utf-8"), str(version))
    assets = publish.find_assets(Path(args.assets_dir))
    publish.check_assets(assets)
    listing = [f"- {asset.kind}: `{asset.name}`" for asset in sorted(assets, key=lambda a: (a.kind, a.name))]
    if args.dry_run:
        done = f"Dry run: draft release {args.tag} not created"
    else:
        with tempfile.TemporaryDirectory(prefix="cosmyx-release-") as scratch:
            staged = publish.stage_assets(assets, Path(scratch) / "upload")
            body_file = Path(scratch) / "body.md"
            write_lf(body_file, body)
            done = publish.publish(args.tag, args.repo, body_file, staged, gh_run)
        # For the build notification: the draft and its download links.
        links = publish.release_links(args.tag, args.repo, gh_run)
        if links is None:
            annotate("warning", f"Could not read back the draft release {args.tag}; the notification has no link.")
        else:
            set_output("release_url", links["url"])
            set_output("release_assets", json.dumps(links["assets"], separators=(",", ":")))
    print(done)
    write_summary("\n".join([f"### Publish: {publish.release_title(args.tag)}", "", f"- {done}.",
                             f"- {profiles.SUMMARY_LINE.format(version)}", *listing]))
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Release mode of the Cosmyx build (decision 0251).")
    parser.add_argument("--root", type=Path, default=repo_root(), help="repository root (default: this checkout)")
    sub = parser.add_subparsers(dest="command", required=True)
    repo_default = os.environ.get("GITHUB_REPOSITORY", "")
    r = sub.add_parser("publisher", help="refuse an actor not listed in RELEASE_PUBLISHER")
    r.add_argument("--actor", required=True, help="login that started the run ($GITHUB_ACTOR)")
    r.add_argument("--publishers", required=True, help="the RELEASE_PUBLISHER variable (comma-separated logins)")
    p = sub.add_parser("plan", help="check the version, render the notes, push branch and tag with --push")
    p.add_argument("--ref", help="full ref of the base branch (default: the branch checked out)")
    p.add_argument("--date", help="release date YYYYMMDD (default: today, UTC)")
    p.add_argument("--write", action="store_true", help="write the notes file")
    p.add_argument("--push", action="store_true", help="commit the notes, tag and push (otherwise a dry run)")
    p.add_argument("--github-output", help="file to append the outputs to (default: $GITHUB_OUTPUT)")
    p.add_argument("--remote", default="origin")
    p.add_argument("--repo", default=repo_default, help="OWNER/NAME (default: $GITHUB_REPOSITORY)")
    q = sub.add_parser("publish", help="create the draft release with the assets")
    q.add_argument("--tag", required=True)
    q.add_argument("--assets-dir", required=True)
    q.add_argument("--notes", required=True)
    q.add_argument("--profile-version", required=True)
    q.add_argument("--repo", default=repo_default, help="OWNER/NAME (default: $GITHUB_REPOSITORY)")
    q.add_argument("--dry-run", action="store_true", help="check and list, publish nothing")
    return parser


def main(argv: Iterable[str] | None = None, gh_run: GhRunner | None = None,
         script_run: ScriptRunner | None = None) -> int:
    args = build_parser().parse_args(None if argv is None else list(argv))
    args.root = args.root.resolve()

    def body() -> int:
        try:
            if args.command == "publisher":
                return cmd_publisher(args)
            if args.command == "plan":
                return cmd_plan(args, gh_run or _default_gh, script_run or _default_script)
            return cmd_publish(args, gh_run or _default_gh)
        except (plan.ReleaseError, ValueError, OSError, json.JSONDecodeError) as error:
            write_summary(f"### Release refused\n\n{error}")
            raise CosmyxCIError(str(error)) from None

    return run_main(body)


if __name__ == "__main__":
    use_utf8_stdio()
    sys.exit(main())
