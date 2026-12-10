"""Release of the Cosmyx build (decision 0251).

    release.py publisher --actor LOGIN [--actor LOGIN] --publishers LIST
                       [--release-run ID] [--repo OWNER/NAME]
    release.py cut     [--integration BRANCH] [--version V] [--push]
                       [--github-output PATH] [--remote origin]
    release.py dispatch --ref BRANCH --version V --release-run ID [--dry-run]
                       [--repo OWNER/NAME] [--github-output PATH]
    release.py plan    --ref REF [--expect-version V] [--write] [--push]
                       [--github-output PATH] [--remote origin] [--repo OWNER/NAME]
    release.py publish --tag TAG --assets-dir DIR --notes PATH --profile-version V
                       [--repo OWNER/NAME] [--dry-run]

`publisher` (first step of release.yml and of build.yml's `plan` job in
release mode, dry runs included) refuses the run unless every `--actor`
(github.actor and github.triggering_actor, so a re-run by someone else is
refused) is listed in the repository variable RELEASE_PUBLISHER (logins
separated by commas); an unset or empty list refuses everyone. The workflow
bot, the actor of a build release.yml dispatched, passes only when
`--release-run` (digits only, refused before any API call) names a
dispatched release.yml run of this repository, read back with that very id,
whose two actors are publishers, which is in progress, queued or ended in
success, and which started before this build run ($GITHUB_RUN_ID, read back
too) was created and did not end before it.

`cut` (release.yml `prepare` job) picks the integration branch (default: the
`integration/*` branch with the newest tip commit) and the version (default:
its name, `integration/<version>`), then creates `release/<version>` on the
integration tip with a leased push (`--push`; otherwise a dry run). A release
branch already on that commit is kept; one on any other commit is refused,
never moved or deleted; so is the tag `v<version>` on any other commit,
before anything is pushed. Outputs: integration, version, branch, sha, ref
(the branch the build runs on).

`dispatch` (release.yml `prepare` job, last step) starts build.yml through
the REST API (workflow_dispatch) on that branch with mode=release, os=all,
the release version and this run's id. Outputs: build_run_id, build_run_url
(the id is empty when GitHub does not return the run).

`plan` (build.yml `plan` job, release mode) reads the version in the code
(`scripts/cosmyx/cosmyx_version.py`), refuses a development base, a version
other than `--expect-version`, a version already published or older than the
newest published release, checks the branding as the release build will, and
renders the notes: the global and the profiles changelogs, from
cosmyx-src/changelog/CHANGELOG.md and CHANGELOG_PROFILES.md, since the newest
published release (not draft, not prerelease); a missing file says so in its
section and does not stop the release.
`--write` writes the notes file on the runner (never committed); `--push`
(implies `--write`) tags the base commit `v<version>` (annotated) and pushes
the tag, with the branch `release/<version>` on that same commit when it does
not exist yet, in one atomic push. The release branch is an exact copy of
its base: no commit is ever added to it. Without `--push` it is a dry run:
nothing leaves the runner. A re-dispatch reuses a tag and branch on the same
commit; any other is refused, never deleted. Outputs: display, version, tag,
branch, base, notes, previous, ref (the commit every later job checks out),
reused, changelog (the notes as one JSON string, bounded, for the
notification).

`publish` (build.yml `publish` job) creates the draft release of the tag with
the 7 deliverables and the notes, the body ending with the profile version
marker `profiles.py` reads back. `--dry-run` checks and lists, publishes
nothing.
Outputs (not in a dry run): release_url, release_assets (JSON [{name, url}]).
"""

from __future__ import annotations

import argparse
import base64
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
from release_lib import cut as cut_lib  # noqa: E402
from release_lib import dispatch  # noqa: E402
from release_lib import notes, plan, publish  # noqa: E402
from sync_lib.gitops import TOKEN_ENV  # noqa: E402
from utf8_stdio import use_utf8_stdio  # noqa: E402

# Bound of the notes passed to the notification (notify.py cuts again).
MAX_CHANGELOG = 6000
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


def file_at(root: Path, remote: str, tag: str, path: str) -> str | None:
    """A file at a release tag (None when the tag had none), fetching just that tag when it is not local."""
    shown = git(["show", f"refs/tags/{tag}:{path}"], cwd=root, check=False)
    if shown.returncode != 0:
        if git(["rev-parse", "-q", "--verify", f"refs/tags/{tag}"], cwd=root, check=False).returncode != 0:
            if not fetch_tag(root, remote, tag, 1):
                raise plan.ReleaseError(f"cannot fetch tag {tag} from {remote}")
            shown = git(["show", f"refs/tags/{tag}:{path}"], cwd=root, check=False)
    # A release made before the file existed: every entry is new.
    return shown.stdout if shown.returncode == 0 else None


def changelog_entries(root: Path, remote: str, previous_tag: str | None, path: str) -> list[notes.Entry] | None:
    """New entries of one changelog file since the previous release; None when the release commit lacks it."""
    current = root / path
    if not current.is_file():
        return None
    previous = file_at(root, remote, previous_tag, path) if previous_tag else None
    return notes.new_entries(current.read_text(encoding="utf-8"), previous)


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


def push_env(root: Path, remote: str, environ: Mapping[str, str] | None = None) -> dict[str, str]:
    """git env that pushes to `remote` with UPSTREAM_SYNC_TOKEN when it is set.

    The job token cannot push commits that change .github/workflows, and the
    release branch and tag sit on DEV commits whose workflows differ from the
    default branch's (decision 0255), so the release pushes with the sync
    token, as the integration branch does. The checkout persists the job token
    as an extra header for the remote's host: the same key is reset first
    (an empty value clears the list), then set to the sync token, so only that
    one is sent. The token goes through the env, never the command line.
    A remote that is not HTTP (a local path in the tests) gets no header.
    """
    env = os.environ if environ is None else environ
    token = env.get(TOKEN_ENV, "")
    url = git(["remote", "get-url", remote], cwd=root, check=False).stdout.strip()
    scheme, sep, rest = url.partition("://")
    if not sep or scheme not in ("https", "http"):
        return {}
    if not token:
        annotate("warning", f"{TOKEN_ENV} is not set: pushing with the job token, which cannot push "
                            "commits that change .github/workflows.", title="Release push token")
        return {}
    key = f"http.{scheme}://{rest.split('/', 1)[0]}/.extraheader"
    basic = base64.b64encode(f"x-access-token:{token}".encode("utf-8")).decode("ascii")
    return {"GIT_CONFIG_COUNT": "2", "GIT_CONFIG_KEY_0": key, "GIT_CONFIG_VALUE_0": "",
            "GIT_CONFIG_KEY_1": key, "GIT_CONFIG_VALUE_1": f"AUTHORIZATION: basic {basic}"}


def push_release(root: Path, remote: str, made: plan.Plan, base_sha: str) -> None:
    """Tag the base and push the tag, with the release branch on that same commit when it is new.

    One atomic push: the tag never exists without its branch. The lease makes
    the push refuse a release branch someone created meanwhile; nothing is
    ever forced over an existing ref.
    """
    git(["tag", "-a", made.tag, "-m", f"{plan.PRODUCT} {made.display}", base_sha], cwd=root)
    refs = [f"refs/tags/{made.tag}:refs/tags/{made.tag}"]
    lease = []
    if not made.branch_exists:
        refs.insert(0, f"{base_sha}:refs/heads/{made.branch}")
        lease = [f"--force-with-lease=refs/heads/{made.branch}:"]
    git(["push", "--atomic", *lease, remote, *refs], cwd=root, env=push_env(root, remote))


def bounded_changelog(text: str) -> str:
    """The notes as one JSON string for a job output, cut to MAX_CHANGELOG characters."""
    if len(text) > MAX_CHANGELOG:
        text = text[: MAX_CHANGELOG - 1].rstrip() + "\u2026"
    return json.dumps(text, ensure_ascii=True)


def cmd_plan(args: argparse.Namespace, gh_run: GhRunner, script_run: ScriptRunner) -> int:
    root = args.root
    ref = args.ref or current_ref(root)
    base_sha = git(["rev-parse", "HEAD"], cwd=root).stdout.strip()
    display = display_version(root, script_run)
    listed = git(["ls-remote", "--tags", "--heads", args.remote], cwd=root, check=False)
    if listed.returncode != 0:
        raise plan.ReleaseError(f"git ls-remote {args.remote} failed: {listed.stderr.strip()}")
    remote = plan.parse_ls_remote(listed.stdout)
    made = plan.make_plan(display, ref, remote, published_tags(args.repo, gh_run), base_sha, args.expect_version)
    global_entries = changelog_entries(root, args.remote, made.previous_tag, notes.GLOBAL_PATH)
    profile_entries = changelog_entries(root, args.remote, made.previous_tag, notes.PROFILES_PATH)
    text = notes.render(made.display, made.upstream, made.previous_tag, global_entries, profile_entries)
    branding = branding_gate(root, made.branch, script_run, dict(os.environ))
    print(f"Release {made.display}: tag {made.tag}, branch {made.branch}, from {made.base_branch}")
    counted = ", ".join(f"{len(found)} {kind} entries" if found is not None else f"{path} missing"
                        for kind, path, found in (("global", notes.GLOBAL_PATH, global_entries),
                                                  ("profile", notes.PROFILES_PATH, profile_entries)))
    print(f"Notes since {made.previous_tag or 'the start of the fork'}: {counted} -> {made.notes_path}")
    print()
    print(text)
    if args.write or args.push:
        target = root / made.notes_path
        target.parent.mkdir(parents=True, exist_ok=True)
        write_lf(target, text)
    reused = made.tag_exists and made.branch_exists
    if reused:
        action = f"Reused tag `{made.tag}` and branch `{made.branch}` of an earlier run, on this commit"
    elif args.push:
        push_release(root, args.remote, made, base_sha)
        action = f"Pushed tag `{made.tag}`" + ("" if made.branch_exists else f" and branch `{made.branch}`")
    else:
        action = "Dry run: no branch or tag pushed"
    write_outputs(args.github_output, {
        "display": made.display, "version": made.version, "tag": made.tag, "branch": made.branch,
        "base": made.base_branch, "notes": made.notes_path, "previous": made.previous_tag or "",
        "ref": base_sha, "reused": "true" if reused else "false", "changelog": bounded_changelog(text),
    })
    write_summary("\n".join([
        f"### Plan: release {made.display}", "",
        f"- Base: `{made.base_branch}` at `{base_sha}`", f"- Branch: `{made.branch}`", f"- Tag: `{made.tag}`",
        f"- Build ref: `{base_sha}` (the release branch is an exact copy of it)",
        f"- Notes: {counted} since {made.previous_tag or 'the start of the fork'}",
        f"- Branding check on the release ref: passed ({branding[-1] if branding else 'no output'})",
        f"- {action}.", "", "#### Release notes", "", text,
    ]))
    return EXIT_OK


def cmd_cut(args: argparse.Namespace) -> int:
    root = args.root
    listed = git(["ls-remote", "--tags", "--heads", args.remote], cwd=root, check=False)
    if listed.returncode != 0:
        raise plan.ReleaseError(f"git ls-remote {args.remote} failed: {listed.stderr.strip()}")
    remote = plan.parse_ls_remote(listed.stdout)
    branches = remote.branches
    name = args.integration.strip()
    name = name[len(plan.BRANCH_PREFIX):] if name.startswith(plan.BRANCH_PREFIX) else name
    if not name:
        candidates = [branch for branch in branches if branch.startswith(cut_lib.INTEGRATION_PREFIX)]
        name = cut_lib.newest(candidates, commit_dates(root, args.remote, candidates))
    made = cut_lib.make_cut(name, args.version, branches, remote.tags)
    if made.action == cut_lib.CREATE and args.push:
        # The push needs the commit here: fetch the branch, and push exactly the tip listed above.
        git(["fetch", "--no-tags", "--depth=1", args.remote,
             f"+refs/heads/{made.integration}:refs/cosmyx-release/{made.integration}"], cwd=root)
        git(["push", f"--force-with-lease=refs/heads/{made.branch}:", args.remote,
             f"{made.sha}:refs/heads/{made.branch}"], cwd=root, env=push_env(root, args.remote))
        done = f"Created `{made.branch}` on `{made.sha}`"
    elif made.action == cut_lib.CREATE:
        done = f"Dry run: `{made.branch}` not created; the build runs on `{made.integration}`"
    else:
        done = f"`{made.branch}` is already on `{made.sha}`: kept"
    build_ref = made.branch if made.action == cut_lib.KEEP or args.push else made.integration
    print(done)
    write_outputs(args.github_output, {
        "integration": made.integration, "version": made.version, "branch": made.branch, "sha": made.sha,
        "ref": f"{plan.BRANCH_PREFIX}{build_ref}",
    })
    write_summary("\n".join([
        f"### Cut: release {made.version}", "",
        f"- Integration branch: `{made.integration}` at `{made.sha}`",
        f"- Release branch: `{made.branch}` (an exact copy of the integration tip)",
        f"- {done}.",
    ]))
    return EXIT_OK


def commit_dates(root: Path, remote: str, names: Sequence[str]) -> dict[str, int]:
    """Committer date (epoch seconds) of each remote branch tip, fetched with depth 1."""
    if not names:
        return {}
    scratch = "refs/cosmyx-release/"
    git(["fetch", "--no-tags", "--depth=1", remote,
         *(f"+refs/heads/{name}:{scratch}{name}" for name in names)], cwd=root)
    shown = git(["for-each-ref", "--format=%(refname)%09%(committerdate:unix)", scratch], cwd=root)
    dates = {}
    for line in shown.stdout.splitlines():
        ref, _, stamp = line.partition("\t")
        if stamp.strip().isdigit():
            dates[ref[len(scratch):]] = int(stamp)
    return dates


def read_run(gh_run: GhRunner, repo: str, run_id: int, what: str) -> dict:
    """GET repos/<repo>/actions/runs/<id>, checked to be that very run."""
    result = gh_run(["api", f"repos/{repo or '{owner}/{repo}'}/actions/runs/{run_id}"])
    if result.returncode != 0:
        raise plan.ReleaseError(f"cannot read the {what} {run_id}: {(result.stderr or '').strip()}")
    try:
        run = json.loads(result.stdout or "{}")
    except json.JSONDecodeError as error:
        raise plan.ReleaseError(f"cannot read the {what} {run_id}: {error}") from error
    dispatch.check_read_back(run, run_id, repo)
    return run


def cmd_publisher(args: argparse.Namespace, gh_run: GhRunner) -> int:
    """Every actor given must be a publisher; the workflow bot only for a "Cosmyx release" run of one."""
    lines = []
    for actor in dispatch.unique(args.actor):
        if actor == dispatch.WORKFLOW_BOT and args.release_run:
            release_id = dispatch.check_run_id(args.release_run, "release_run")
            build_id = dispatch.check_run_id(os.environ.get("GITHUB_RUN_ID", ""), "GITHUB_RUN_ID")
            release_run = read_run(gh_run, args.repo, release_id, "release run")
            publisher = dispatch.check_release_run(release_run, args.publishers)
            dispatch.check_release_window(release_run, read_run(gh_run, args.repo, build_id, "build run"))
            lines.append(f"@{actor} may make a release: it started this build for 'Cosmyx release' run"
                         f" {args.release_run} of @{publisher}, listed in RELEASE_PUBLISHER")
        else:
            plan.check_publisher(actor, args.publishers)
            lines.append(f"@{actor} may make a release: listed in RELEASE_PUBLISHER")
    for line in lines:
        print(line)
    write_summary("\n".join(f"- Release publisher: {line}." for line in lines))
    return EXIT_OK


def cmd_dispatch(args: argparse.Namespace, gh_run: GhRunner) -> int:
    inputs = dispatch.build_inputs(plan.normalize_version(args.version), args.dry_run, args.release_run)
    result = gh_run(dispatch.dispatch_args(args.repo, args.ref, inputs))
    if result.returncode != 0:
        raise plan.ReleaseError(f"cannot start {dispatch.BUILD_WORKFLOW} on {args.ref}:"
                                f" {(result.stderr or '').strip()}")
    server = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
    run = dispatch.started(result.stdout, server, args.repo, args.ref)
    if not run.run_id:
        annotate("warning", f"GitHub did not return the started build run; find it at {run.url}")
    print(f"Started {dispatch.BUILD_WORKFLOW} in release mode on {args.ref}: {run.url}")
    write_outputs(args.github_output, {"build_run_id": run.run_id, "build_run_url": run.url})
    write_summary("\n".join([
        "### Release build started", "",
        f"- `{dispatch.BUILD_WORKFLOW}` dispatched on `{args.ref}` with mode `release`, os `all`,"
        f" release version `{inputs['release_version']}`, dry run `{inputs['dry_run']}`.",
        f"- Build run: {run.url}" + (f" (id {run.run_id})" if run.run_id else " (run id not returned)") + ".",
        "- The build sends the release notification (release-done or release-failed).",
    ]))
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
    r.add_argument("--actor", required=True, action="append",
                   help="login to check; repeat it for github.actor and github.triggering_actor, each must pass")
    r.add_argument("--publishers", required=True, help="the RELEASE_PUBLISHER variable (comma-separated logins)")
    r.add_argument("--release-run", default="",
                   help=f"'Cosmyx release' run id that dispatched this build (accepts {dispatch.WORKFLOW_BOT})")
    r.add_argument("--repo", default=repo_default, help="OWNER/NAME (default: $GITHUB_REPOSITORY)")
    d = sub.add_parser("dispatch", help="start build.yml in release mode on the release branch")
    d.add_argument("--ref", required=True, help="branch to build (release/<version>, refs/heads/ optional)")
    d.add_argument("--version", required=True, help="release version the code must carry")
    d.add_argument("--dry-run", action="store_true", help="dispatch a dry-run release build")
    d.add_argument("--release-run", required=True, help="id of this 'Cosmyx release' run ($GITHUB_RUN_ID)")
    d.add_argument("--repo", default=repo_default, help="OWNER/NAME (default: $GITHUB_REPOSITORY)")
    d.add_argument("--github-output", help="file to append the outputs to (default: $GITHUB_OUTPUT)")
    c = sub.add_parser("cut", help="create release/<version> on the integration tip with --push")
    c.add_argument("--integration", default="", help="integration branch (default: the newest integration/*)")
    c.add_argument("--version", default="", help="release version (default: from the integration branch name)")
    c.add_argument("--push", action="store_true", help="push the release branch (otherwise a dry run)")
    c.add_argument("--github-output", help="file to append the outputs to (default: $GITHUB_OUTPUT)")
    c.add_argument("--remote", default="origin")
    p = sub.add_parser("plan", help="check the version, render the notes, push branch and tag with --push")
    p.add_argument("--ref", help="full ref of the base branch (default: the branch checked out)")
    p.add_argument("--expect-version", default="", help="refuse a code version other than this one")
    p.add_argument("--write", action="store_true", help="write the notes file")
    p.add_argument("--push", action="store_true", help="tag and push (otherwise a dry run)")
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
                return cmd_publisher(args, gh_run or _default_gh)
            if args.command == "dispatch":
                return cmd_dispatch(args, gh_run or _default_gh)
            if args.command == "cut":
                return cmd_cut(args)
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
