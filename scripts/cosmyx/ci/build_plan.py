"""Plan a Cosmyx build run (`.github/workflows/build.yml`, decision 0248).

    build_plan.py plan --os OS --mode MODE [--macos-runner LABEL] [--github-output PATH]
    build_plan.py profile-version --mode MODE --run-number N [--github-output PATH]
    build_plan.py display-version --mode MODE [--github-output PATH]
    build_plan.py feature-tests --mode MODE
    build_plan.py decisions
    build_plan.py brand-mode --mode MODE
    build_plan.py trad --mode MODE --out DIR
    build_plan.py outcome --mode MODE [--os OS] [--dry-run BOOL] [--needs-json JSON] [--github-output PATH]

`plan` turns the two dispatch inputs into the build matrix and the per-mode
settings every later job reads. A release always builds the three OS: a single
OS is refused. The workflow runs one chain of jobs per OS (deps, app, checks),
so a failed OS never skips another: `has_<os>` says whether the OS is built and
`<os>_matrix` always holds that OS's legs, so a skipped job never sees an empty
matrix. The other subcommands call the feature-owned scripts
(`scripts/cosmyx/cosmyx_version.py`, `scripts/cosmyx/run_script_tests.py`) and
T4's `profiles.py compute` by subprocess, after a presence check: absent in dev
mode is a notice and a skip, absent in release mode is a failure (contract 1.3).
`decisions` runs the decision register check (`scripts/cosmyx/decisions.py`)
when the branch has it, and skips with a notice in every mode otherwise: the
register is not part of what a release ships (decision 0256).
`brand-mode` chooses and exports COSMYX_BRAND_MODE exactly as the prepare
action does (`prepare.py --only-brand-mode`), so the tests job runs the
feature tests in the mode the build uses: strict in release mode.
`trad` builds the Cosmyx translations once for the run, in the plan job
(`prepare.py --trad-out DIR`, decision 0258): every build leg copies DIR.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Mapping, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import (  # noqa: E402
    EXIT_FAILED,
    EXIT_OK,
    EXIT_USAGE,
    CosmyxCIError,
    annotate,
    repo_root,
    run_main,
    write_summary,
)
from utf8_stdio import use_utf8_stdio  # noqa: E402

OS_CHOICES = ("all", "macos", "windows", "linux")
MODES = ("dev", "release")
FAMILIES = ("linux", "windows", "macos")
DEFAULT_MACOS_RUNNER = "macos-15"

# One build leg per (OS, arch). The Linux amd64 arch stays empty on purpose: it
# keeps upstream's 'linux-clang' deps cache key and its unsuffixed names.
LEGS: dict[str, list[dict[str, str]]] = {
    "linux": [
        {"name": "Linux x64", "family": "linux", "os": "ubuntu-24.04", "arch": ""},
        {"name": "Linux aarch64", "family": "linux", "os": "ubuntu-24.04-arm", "arch": "aarch64"},
    ],
    "windows": [
        {"name": "Windows x64", "family": "windows", "os": "windows-latest", "arch": "x64"},
        {"name": "Windows arm64", "family": "windows", "os": "windows-11-vs2026-arm", "arch": "arm64"},
    ],
    "macos": [
        {"name": "macOS arm64", "family": "macos", "os": "", "arch": "arm64"},
        {"name": "macOS x86_64", "family": "macos", "os": "", "arch": "x86_64"},
    ],
}

# Runners of the checks jobs, one per OS (macOS: the planned macOS runner).
CHECK_RUNNERS = {"linux": "ubuntu-24.04", "windows": "windows-latest", "macos": ""}

# The seven artifacts a run of os=all uploads (plan section 2). Patterns cover
# both the CosmoSlice names (package_names.py present) and upstream's names.
ARTIFACT_KINDS = {
    "macos": ["macOS universal DMG"],
    "windows": [
        "Windows x64 installer",
        "Windows x64 portable",
        "Windows arm64 installer",
        "Windows arm64 portable",
    ],
    "linux": ["Linux x64 AppImage", "Linux aarch64 AppImage"],
}

PROFILE_INDEX = Path("resources", "profiles", "Cosmyx.json")
VERSION_SCRIPT = Path("scripts", "cosmyx", "cosmyx_version.py")
FEATURE_TESTS = Path("scripts", "cosmyx", "run_script_tests.py")
DECISIONS_SCRIPT = Path("scripts", "cosmyx", "decisions.py")
PROFILES_SCRIPT = Path(__file__).resolve().parent / "profiles.py"
# The prepare action's script, beside these CI scripts: the one place that chooses the branding mode.
PREPARE_SCRIPT = Path(__file__).resolve().parents[3] / ".github" / "actions" / "prepare" / "prepare.py"
VERSION_RE = re.compile(r"^[0-9]{2}\.[0-9]{2}\.[0-9]{2}\.[0-9]{2}$", re.ASCII)
UPSTREAM_VERSION_RE = re.compile(r'^\s*set\(\s*SoftFever_VERSION\s+"([^"]*)"\s*\)', re.MULTILINE)


def emit(outputs: Mapping[str, str], github_output: str | None) -> None:
    """Write outputs to the given file (GITHUB_OUTPUT), or print them."""
    lines = []
    for name, value in outputs.items():
        if "\n" in value:
            raise CosmyxCIError(f"output {name} must be one line")
        lines.append(f"{name}={value}")
    text = "\n".join(lines) + "\n"
    if github_output:
        with open(github_output, "a", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
    else:
        sys.stdout.write(text)


def skip_or_fail(mode: str, path: Path) -> None:
    """Contract 1.3: absent feature file -> dev skips, release fails."""
    if mode == "release":
        raise CosmyxCIError(
            f"{path.as_posix()} is not on this branch; a release needs it. "
            "Dispatch the release from the integration branch that carries it."
        )
    annotate("notice", f"Skipped: {path.as_posix()} is not on this branch")
    write_summary(f"Skipped: {path.as_posix()} is not on this branch\n")


def check_mode(mode: str) -> None:
    if mode not in MODES:
        raise CosmyxCIError(f"mode must be one of {', '.join(MODES)}, not {mode!r}", EXIT_USAGE)


def build_plan(os_input: str, mode: str, macos_runner: str = "") -> dict[str, str]:
    """The outputs of the plan job (contract 1.10) except the version ones."""
    check_mode(mode)
    if os_input not in OS_CHOICES:
        raise CosmyxCIError(f"os must be one of {', '.join(OS_CHOICES)}, not {os_input!r}", EXIT_USAGE)
    if mode == "release" and os_input != "all":
        raise CosmyxCIError(
            f"A release builds all three OS; os={os_input} was chosen. Dispatch again with os=all."
        )
    runner = macos_runner.strip() or DEFAULT_MACOS_RUNNER
    families = list(FAMILIES) if os_input == "all" else [os_input]
    legs_of = {
        family: [dict(leg, os=runner) if family == "macos" else dict(leg) for leg in LEGS[family]]
        for family in FAMILIES
    }
    legs = [leg for family in families for leg in legs_of[family]]
    checks = {family: CHECK_RUNNERS[family] or runner for family in FAMILIES}
    expected = [kind for family in families for kind in ARTIFACT_KINDS[family]]
    release = mode == "release"
    outputs = {
        "matrix": json.dumps({"include": legs}, separators=(",", ":")),
        "checks_runners": json.dumps(checks, separators=(",", ":")),
        "oses": json.dumps(families, separators=(",", ":")),
        "macos_runner": runner,
        "sign_windows": "true" if release else "false",
        "retention_days": "0" if release else "7",
        "artifact_count": str(len(expected)),
    }
    for family in FAMILIES:
        outputs[f"{family}_matrix"] = json.dumps({"include": legs_of[family]}, separators=(",", ":"))
        outputs[f"has_{family}"] = "true" if family in families else "false"
    return outputs


def read_upstream_version(root: Path) -> str:
    try:
        text = (root / "version.inc").read_text(encoding="utf-8")
    except OSError as error:
        raise CosmyxCIError(
            f"Cannot read version.inc at the repository root ({error.strerror or error}); "
            "check out a full OrcaSlicer tree."
        ) from None
    match = UPSTREAM_VERSION_RE.search(text)
    if not match:
        raise CosmyxCIError("version.inc has no SoftFever_VERSION line")
    return match.group(1)


def run_script(args: Sequence[str], root: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, *args], cwd=root, capture_output=True, text=True, encoding="utf-8"
    )


def cmd_plan(args: argparse.Namespace) -> int:
    outputs = build_plan(args.os, args.mode, args.macos_runner)
    emit(outputs, args.github_output)
    write_summary(
        f"### Plan: {args.mode} build of {args.os}\n\n"
        f"- Legs: {', '.join(leg['name'] for leg in json.loads(outputs['matrix'])['include'])}\n"
        f"- Artifacts expected: {outputs['artifact_count']}\n"
        f"- Windows signed: {outputs['sign_windows']}; macOS signed and notarized\n"
    )
    return EXIT_OK


def cmd_profile_version(args: argparse.Namespace) -> int:
    check_mode(args.mode)
    root = args.root
    if not (root / PROFILE_INDEX).is_file():
        skip_or_fail(args.mode, PROFILE_INDEX)
        emit({"profile_version": ""}, args.github_output)
        return EXIT_OK
    result = run_script(
        [str(PROFILES_SCRIPT), "compute", "--run-number", str(args.run_number), "--root", str(root)], root
    )
    sys.stderr.write(result.stderr)
    if result.returncode != 0:
        sys.stdout.write(result.stdout)
        raise CosmyxCIError("profiles.py compute refused this run's profile version (see above)")
    lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    version = lines[-1] if lines else ""
    if not VERSION_RE.match(version):
        raise CosmyxCIError(f"profiles.py compute printed {version!r}, not an AA.BB.CC.DD version")
    emit({"profile_version": version}, args.github_output)
    write_summary(f"Cosmyx profile version: {version}\n")
    return EXIT_OK


def cmd_display_version(args: argparse.Namespace) -> int:
    check_mode(args.mode)
    root = args.root
    if (root / VERSION_SCRIPT).is_file():
        result = run_script([str(VERSION_SCRIPT), "version"], root)
        if result.returncode != 0:
            sys.stderr.write(result.stderr)
            raise CosmyxCIError(f"{VERSION_SCRIPT.as_posix()} version failed (see above)")
        version = result.stdout.strip().splitlines()[-1].strip() if result.stdout.strip() else ""
        if not version:
            raise CosmyxCIError(f"{VERSION_SCRIPT.as_posix()} version printed nothing")
    else:
        skip_or_fail(args.mode, VERSION_SCRIPT)
        version = read_upstream_version(root)
    emit({"version": version}, args.github_output)
    write_summary(f"Display version: {version}\n")
    return EXIT_OK


def cmd_feature_tests(args: argparse.Namespace) -> int:
    check_mode(args.mode)
    root = args.root
    if not (root / FEATURE_TESTS).is_file():
        skip_or_fail(args.mode, FEATURE_TESTS)
        return EXIT_OK
    # Output goes straight to the log: the test runner prints its own report.
    code = subprocess.run([sys.executable, str(FEATURE_TESTS)], cwd=root).returncode
    if code != 0:
        raise CosmyxCIError(f"{FEATURE_TESTS.as_posix()} failed (exit {code}); fix the failing tests above")
    return EXIT_OK


def cmd_decisions(args: argparse.Namespace) -> int:
    root = args.root
    if not (root / DECISIONS_SCRIPT).is_file():
        annotate("notice", f"Skipped: {DECISIONS_SCRIPT.as_posix()} is not on this branch")
        write_summary(f"Skipped: {DECISIONS_SCRIPT.as_posix()} is not on this branch\n")
        return EXIT_OK
    # Output goes straight to the log: the script lists the register or names the bad files.
    code = subprocess.run([sys.executable, str(DECISIONS_SCRIPT)], cwd=root).returncode
    if code != 0:
        raise CosmyxCIError(f"{DECISIONS_SCRIPT.as_posix()} failed (exit {code}); fix the decision files named above")
    return EXIT_OK


def cmd_brand_mode(args: argparse.Namespace) -> int:
    check_mode(args.mode)
    # Output goes straight to the log and GITHUB_ENV: prepare.py prints the mode or the ::error.
    code = subprocess.run([sys.executable, str(PREPARE_SCRIPT), "--mode", args.mode, "--root", str(args.root),
                           "--only-brand-mode"], cwd=args.root).returncode
    if code != 0:
        raise CosmyxCIError(f"The branding mode cannot be chosen (prepare.py exit {code}); see the log above.")
    return EXIT_OK


def cmd_trad(args: argparse.Namespace) -> int:
    check_mode(args.mode)
    # Output goes straight to the log: prepare.py and trad.py print the languages or the ::error.
    code = subprocess.run([sys.executable, str(PREPARE_SCRIPT), "--mode", args.mode, "--root", str(args.root),
                           "--trad-out", str(args.out)], cwd=args.root).returncode
    if code != 0:
        raise CosmyxCIError(f"The Cosmyx translations cannot be built (prepare.py exit {code}); see the log above.")
    return EXIT_OK


def failed_items(needs: Mapping[str, object], run_url: str = "") -> list[dict[str, str]]:
    """Notify items for every job of `needs` that did not succeed or skip."""
    items = []
    for job in sorted(needs):
        value = needs[job]
        result = value.get("result") if isinstance(value, dict) else None
        if result in ("failure", "cancelled"):
            item = {"kind": "job", "id": f"{job}: {result}"}
            if run_url:
                item["url"] = run_url
            items.append(item)
    return items


def _changelog(plan_out: Mapping[str, object]) -> str | None:
    """The release notes the plan job passed as one JSON string, or None."""
    try:
        text = json.loads(plan_out.get("changelog") or "null")
    except (json.JSONDecodeError, TypeError):
        return None
    return text if isinstance(text, str) and text else None


def _release(publish: Mapping[str, object], changelog: str | None = None) -> dict[str, object] | None:
    """Draft release {url, assets, changelog} from the publish job's outputs and the plan's notes, or None."""
    outputs = publish.get("outputs") if isinstance(publish.get("outputs"), dict) else {}
    url = outputs.get("release_url") if isinstance(outputs, dict) else None
    if not isinstance(url, str) or not url:
        # No draft (a failed or dry run): the notes still tell what the release holds.
        return {"url": None, "assets": [], "changelog": changelog} if changelog else None
    try:
        assets = json.loads(outputs.get("release_assets") or "[]")
    except (json.JSONDecodeError, TypeError):
        assets = []
    if not isinstance(assets, list):
        assets = []
    release: dict[str, object] = {
        "url": url, "assets": [a for a in assets if isinstance(a, dict) and set(a) <= {"name", "url"}]}
    if changelog:
        release["changelog"] = changelog
    return release


def cmd_outcome(args: argparse.Namespace) -> int:
    """Notification of the run: build-done (release-done in release mode) when no job failed, else the failed jobs."""
    check_mode(args.mode)
    raw = args.needs_json if args.needs_json is not None else os.environ.get("NEEDS_JSON", "{}")
    try:
        needs = json.loads(raw or "{}")
    except json.JSONDecodeError as error:
        raise CosmyxCIError(f"--needs-json is not JSON: {error}", EXIT_USAGE)
    if not isinstance(needs, dict):
        raise CosmyxCIError("--needs-json must be a JSON object", EXIT_USAGE)
    server = os.environ.get("GITHUB_SERVER_URL", "")
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    run_id = os.environ.get("GITHUB_RUN_ID", "")
    run_url = f"{server}/{repo}/actions/runs/{run_id}" if server and repo and run_id else ""
    items = failed_items(needs, run_url)
    plan_job = needs.get("plan") if isinstance(needs.get("plan"), dict) else {}
    plan_out = plan_job.get("outputs") if isinstance(plan_job.get("outputs"), dict) else {}
    context = {
        "mode": args.mode,
        "os": args.os or None,
        "dry_run": {"true": True, "false": False}.get(args.dry_run.strip().lower()),
        "version": plan_out.get("version") or None,
        "profile_version": plan_out.get("profile_version") or None,
    }
    publish = needs.get("publish") if isinstance(needs.get("publish"), dict) else {}
    release = _release(publish, _changelog(plan_out)) if args.mode == "release" else None
    if items:
        problem = "release-failed" if args.mode == "release" else "build-failed"
        outcome = "failure" if any(item["id"].endswith(": failure") for item in items) else "cancelled"
        # Job ids come from the workflow, but keep the one-line output safe anyway.
        names = ", ".join(" ".join(item["id"].rsplit(":", 1)[0].split()) for item in items)
        summary = f"Cosmyx build ({args.mode}) failed in {names}"
    else:
        problem = "release-done" if args.mode == "release" else "build-done"
        outcome = "success"
        summary = " ".join(f"Cosmyx build ({args.mode}) succeeded: version {context['version'] or 'unknown'}, "
                           f"profiles {context['profile_version'] or 'unknown'}".split())
    emit(
        {
            "problem": problem,
            "outcome": outcome,
            "items": json.dumps(items, separators=(",", ":")),
            "summary": summary,
            "context": json.dumps(context, separators=(",", ":")),
            "release": json.dumps(release, separators=(",", ":")) if release else "",
        },
        args.github_output,
    )
    return EXIT_OK


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="build_plan.py", description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=None, help="repository root (default: this checkout)")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("plan", help="matrix and per-mode settings")
    p.add_argument("--os", required=True)
    p.add_argument("--mode", required=True)
    p.add_argument("--macos-runner", default="")
    p.add_argument("--github-output")

    p = sub.add_parser("profile-version", help="profile version stamped by every OS job")
    p.add_argument("--mode", required=True)
    p.add_argument("--run-number", required=True, type=int)
    p.add_argument("--github-output")

    p = sub.add_parser("display-version", help="display version of the build")
    p.add_argument("--mode", required=True)
    p.add_argument("--github-output")

    p = sub.add_parser("feature-tests", help="run the feature script tests when present")
    p.add_argument("--mode", required=True)

    sub.add_parser("decisions", help="run the decision register check when present")

    p = sub.add_parser("brand-mode", help="choose and export COSMYX_BRAND_MODE as the prepare action does")
    p.add_argument("--mode", required=True)

    p = sub.add_parser("trad", help="build the Cosmyx translations once for every leg (prepare.py --trad-out)")
    p.add_argument("--mode", required=True)
    p.add_argument("--out", required=True, type=Path)

    p = sub.add_parser("outcome", help="notify problem, outcome, items and context from toJSON(needs)")
    p.add_argument("--mode", required=True)
    p.add_argument("--os", default="", help="the os dispatch input")
    p.add_argument("--dry-run", default="", help="the dry_run dispatch input (true or false)")
    p.add_argument("--needs-json", default=None)
    p.add_argument("--github-output")

    try:
        args = parser.parse_args(argv)
    except SystemExit as error:
        raise CosmyxCIError("usage error (see above)", EXIT_USAGE) if error.code else error
    if args.root is None:
        args.root = repo_root()
    return args


COMMANDS = {
    "plan": cmd_plan,
    "profile-version": cmd_profile_version,
    "display-version": cmd_display_version,
    "feature-tests": cmd_feature_tests,
    "decisions": cmd_decisions,
    "brand-mode": cmd_brand_mode,
    "trad": cmd_trad,
    "outcome": cmd_outcome,
}


def main(argv: Sequence[str] | None = None) -> int:
    def body() -> int:
        args = parse_args(sys.argv[1:] if argv is None else argv)
        return COMMANDS[args.command](args)

    return run_main(body)


if __name__ == "__main__":
    use_utf8_stdio()
    sys.exit(main())
