"""Command line of the Cosmyx release (decision 0236).

    cli.py plan     [--ref REF] [--intro TEXT] [--date YYYYMMDD] [--write]
                    [--github-output FILE] [--summary FILE]
    cli.py branding --branch release/<version>_<date> [--summary FILE]

`plan` reads the version from the code, checks the remote for the tag and the
release branch, and prints the release names and notes; nothing is written
unless `--write` (the notes file only: the workflow commits, tags and pushes).
Without `--ref` it plans from the branch checked out here, so `just
release-plan` is a dry run of what RELEASE mode would do from that branch.

`branding` runs the branding check as the release build will (on the release
ref) and fails with its errors.
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cosmyx_version  # noqa: E402
from release import notes, plan  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[3]
CHANGELOG = "CHANGELOG.md"


def git(root: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, encoding="utf-8", check=check)


def current_ref(root: Path) -> str:
    result = git(root, "symbolic-ref", "-q", "HEAD", check=False)
    if result.returncode != 0:
        raise plan.ReleaseError("HEAD is detached: pass --ref refs/heads/<branch>")
    return result.stdout.strip()


def remote_refs(root: Path, remote: str) -> tuple[list[str], list[str]]:
    result = git(root, "ls-remote", "--tags", "--heads", remote, check=False)
    if result.returncode != 0:
        raise plan.ReleaseError(f"git ls-remote {remote} failed: {result.stderr.strip()}")
    return plan.parse_ls_remote(result.stdout)


def changelog_at(root: Path, remote: str, tag: str) -> str:
    """CHANGELOG.md of a release tag, fetching just that tag when it is not local."""
    shown = git(root, "show", f"refs/tags/{tag}:{CHANGELOG}", check=False)
    if shown.returncode != 0:
        fetched = git(root, "fetch", "--no-tags", "--depth", "1", remote, f"refs/tags/{tag}:refs/tags/{tag}",
                      check=False)
        if fetched.returncode != 0:
            raise plan.ReleaseError(f"cannot fetch tag {tag}: {fetched.stderr.strip()}")
        shown = git(root, "show", f"refs/tags/{tag}:{CHANGELOG}", check=False)
    if shown.returncode != 0:
        # A release made before the changelog existed: every entry is new.
        return ""
    return shown.stdout


def write_outputs(path: str | None, values: dict[str, str]) -> None:
    if not path:
        return
    with open(path, "a", encoding="utf-8", newline="\n") as out:
        for key, value in values.items():
            out.write(f"{key}={value}\n")


def append_summary(path: str | None, text: str) -> None:
    if path:
        with open(path, "a", encoding="utf-8", newline="\n") as out:
            out.write(text.rstrip("\n") + "\n\n")


def cmd_plan(args: argparse.Namespace) -> int:
    root = args.root
    ref = args.ref or current_ref(root)
    today = dt.datetime.strptime(args.date, "%Y%m%d").date() if args.date else dt.datetime.now(dt.timezone.utc).date()
    display = cosmyx_version.display_version(root)
    tags, branches = remote_refs(root, args.remote)
    release = plan.make_plan(display, ref, tags, branches, today)
    previous = changelog_at(root, args.remote, release.previous_tag) if release.previous_tag else None
    current = (root / CHANGELOG).read_text(encoding="utf-8")
    entries = notes.new_entries(current, previous)
    text = notes.render(release.display, cosmyx_version.upstream_version(root), entries, release.previous_tag,
                        args.intro)
    print(f"Release {release.display}: tag {release.tag}, branch {release.branch}, from {release.base_branch}")
    print(f"Notes since {release.previous_tag or 'the start of the fork'}: {len(entries)} entries -> {release.notes_path}")
    print()
    print(text)
    if args.write:
        target = root / release.notes_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="\n")
    write_outputs(args.github_output, {
        "display": release.display, "version": release.version, "tag": release.tag, "branch": release.branch,
        "base": release.base_branch, "notes": release.notes_path, "previous": release.previous_tag or "",
    })
    append_summary(args.summary, f"### Release {release.display}\n\n"
                   f"- Base: `{release.base_branch}`\n- Branch: `{release.branch}`\n- Tag: `{release.tag}`\n"
                   f"- Notes: `{release.notes_path}`, {len(entries)} entries since "
                   f"{release.previous_tag or 'the start of the fork'}")
    return 0


def run_with_env(args: list[str], env: dict) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True, encoding="utf-8", env=env)


def cmd_branding(args: argparse.Namespace) -> int:
    ok, lines = plan.branding_gate(args.root, args.branch, run_with_env, dict(os.environ))
    for line in lines:
        print(line)
    if ok:
        append_summary(args.summary, "Branding check (release ref): passed.")
        return 0
    print("::error::Branding would fail the release build: fix the errors listed above in the"
          " branding tables (add a row for a new OrcaSlicer image, correct a row's count or text), check"
          " again with `COSMYX_BRAND_REF=refs/heads/release/x just brand-check`, then start the release"
          " again. No branch or tag was created.")
    body = "\n".join(f"    {line}" for line in lines)
    append_summary(args.summary, "### Release refused: branding check failed\n\n"
                   "A release build fails on any branding error (image, product name or colour), so no"
                   " branch or tag was created. Fix these errors in the branding tables (add a row for a"
                   " new OrcaSlicer image, correct a row's count or text), check again with"
                   " `COSMYX_BRAND_REF=refs/heads/release/x just brand-check`, then start the release"
                   " again:\n\n" + body)
    return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Plan a Cosmyx release (decision 0236).")
    parser.add_argument("--root", type=Path, default=REPO_ROOT, help="repository root (default: this checkout)")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("plan", help="print the release names and notes (dry run unless --write)")
    p.add_argument("--ref", help="full ref of the base branch (default: the branch checked out)")
    p.add_argument("--intro", default="", help="text placed before the notes")
    p.add_argument("--date", help="release date YYYYMMDD (default: today, UTC)")
    p.add_argument("--remote", default="origin")
    p.add_argument("--write", action="store_true", help="write the notes file")
    p.add_argument("--github-output")
    p.add_argument("--summary")
    b = sub.add_parser("branding", help="check the branding as the release build will")
    b.add_argument("--branch", required=True)
    b.add_argument("--summary")
    args = parser.parse_args(argv)
    args.root = args.root.resolve()
    try:
        return cmd_plan(args) if args.command == "plan" else cmd_branding(args)
    except (plan.ReleaseError, cosmyx_version.VersionError, ValueError, OSError) as error:
        print(f"::error::{error}")
        append_summary(getattr(args, "summary", None), f"### Release refused\n\n{error}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
