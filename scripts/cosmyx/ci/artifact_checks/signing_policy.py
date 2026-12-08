"""Which signing rules apply to a build run (decisions 0098, 0144, 0156, 0232, 0233, 0252).

The Cosmyx build (`.github/workflows/build.yml`, decision 0252) signs by its
`mode` input: dev signs and notarizes macOS and leaves Windows unsigned by
design; release signs both. `build_modes` gives the two modes the checks of
that build apply, from the mode and which secrets are set. A release whose
secrets are missing is a failure (`release_unsigned_records`), never a quiet
unsigned release.

The run-based rules below are kept for checking runs of the older workflows
("Build all", "Cosmyx dev build") with `cli.py local`:

The build signs Windows when the 0232 predicate holds: not the upstream
repository, a "Build all" run, not a pull request, on a release/* branch or a
v* tag (what "Cosmyx build" in RELEASE mode builds, decision 0236), and the
six Azure secrets are set. Azure Artifact Signing counts every signature
against a monthly quota, so every other build (DEV, MIXED, feature branches,
the Cosmyx dev build, pull requests) stays unsigned on purpose. The secrets cannot be read back from the build
run, so the check job reads whether they are set itself (they are repository
secrets, the same for both workflows). The checks mirror the predicate:

- enforce: the build was signed, every rule is a failure when broken;
- not-configured: a run that would be signed, but the secrets are not all set,
  so the build is unsigned on purpose; reported with a notice (a failure in
  strict mode);
- unsigned-by-design: not a release build; every signature
  check is an explicit skip that names this decision, never a silent pass.
  The other Windows checks (payload, names, required set) still apply;
- report: a run of the upstream repository; signatures are reported only.

macOS has its own seven Apple secrets (decision 0151) and no signing quota:
every build of this repository signs macOS (decision 0233), "Build all" or the
Cosmyx dev build, any event and branch, MIXED included. `mac_mode` is
`enforce` or `not-configured` (the same secrets rule), and `report` only for
the upstream repository and a pull request from a fork, which gets no
secrets and cannot sign (`MAC_REPORT_REASONS` says which).
"""

from __future__ import annotations

import re
from collections.abc import Mapping

UPSTREAM_REPOSITORY = "OrcaSlicer/OrcaSlicer"
BUILD_ALL = "Build all"
DEV_BUILD = "Cosmyx dev build"
COSMYX_BUILD = "Cosmyx build"
BUILD_MODES = ("dev", "release")
# A run's head_branch is the branch name, or the tag name for a tag run: the
# build hook tests the full refs refs/heads/release/* and refs/tags/v*.
RELEASE_BRANCH_PREFIX = "release/"
RELEASE_TAG = re.compile(r"v[0-9]")
ENFORCE, NOT_CONFIGURED, REPORT = "enforce", "not-configured", "report"
UNSIGNED_BY_DESIGN = "unsigned-by-design"
MODES = (ENFORCE, NOT_CONFIGURED, UNSIGNED_BY_DESIGN, REPORT)
NOTICE = "Windows signing not configured (0098): reported, not enforced"
BY_DESIGN_NOTICE = "Windows unsigned by design (not a release build, decision 0232)"
SIGNING_SECRETS = (
    "AZURE_CLIENT_ID", "AZURE_TENANT_ID", "AZURE_SUBSCRIPTION_ID",
    "AZURE_TRUSTED_SIGNING_ENDPOINT", "AZURE_CODE_SIGNING_NAME", "AZURE_CERT_PROFILE_NAME",
)
MAC_NOTICE = "macOS signing not configured (0151): reported, not enforced"
MAC_SIGNING_SECRETS = (
    "BUILD_CERTIFICATE_BASE64", "P12_PASSWORD", "KEYCHAIN_PASSWORD", "MACOS_CERTIFICATE_ID",
    "APPLE_DEV_ACCOUNT", "APP_PWD", "TEAM_ID",
)
MAC_REPORT_REASONS = {
    "upstream": "upstream repository, never signed by Cosmyx (decision 0233)",
    "fork": "pull request from a fork: GitHub gives it no secrets, it cannot sign (decision 0233)",
}
SECRET_ENV_PREFIX = "COSMYX_HAS_"


def secrets_from_env(env: Mapping[str, str]) -> dict[str, bool]:
    """Which signing secrets are set, from COSMYX_HAS_<SECRET>=true|false (the
    workflow writes `secrets.X != ''` there, never the secret itself)."""
    return {name: env.get(SECRET_ENV_PREFIX + name, "").strip().lower() == "true"
            for name in SIGNING_SECRETS + MAC_SIGNING_SECRETS}


def missing_secrets(secrets: Mapping[str, bool], names: tuple[str, ...] = SIGNING_SECRETS) -> list[str]:
    return [name for name in names if not secrets.get(name)]


def workflow_of(run: dict) -> str:
    """The workflow name of a build run (the API's `name`)."""
    return run.get("name") or ""


def is_release_ref(head_branch: str) -> bool:
    """A release/* branch or a v* tag, as a run's head_branch names them."""
    return head_branch.startswith(RELEASE_BRANCH_PREFIX) or bool(RELEASE_TAG.match(head_branch))


def would_sign(repository: str, event: str, head_branch: str, workflow: str = BUILD_ALL) -> bool:
    """The 0232 predicate without the secrets."""
    return (repository != UPSTREAM_REPOSITORY and workflow == BUILD_ALL and event != "pull_request"
            and is_release_ref(head_branch))


def mode(repository: str, event: str, head_branch: str, secrets: Mapping[str, bool],
         workflow: str = BUILD_ALL) -> str:
    if repository == UPSTREAM_REPOSITORY:
        return REPORT
    if not would_sign(repository, event, head_branch, workflow):
        return UNSIGNED_BY_DESIGN
    return NOT_CONFIGURED if missing_secrets(secrets) else ENFORCE


def mode_for_run(run: dict, secrets: Mapping[str, bool]) -> str:
    return mode(run["repository"]["full_name"], run.get("event", ""), run.get("head_branch") or "", secrets,
                workflow_of(run))


def from_fork(run: dict) -> bool:
    """A pull request whose head is another repository: no secrets, no OIDC."""
    head = (run.get("head_repository") or {}).get("full_name")
    return run.get("event") == "pull_request" and head != run["repository"]["full_name"]


def mac_report_reason(run: dict) -> str:
    """Why macOS signatures are only reported for this run, or '' when they are checked."""
    if run["repository"]["full_name"] == UPSTREAM_REPOSITORY:
        return MAC_REPORT_REASONS["upstream"]
    if from_fork(run):
        return MAC_REPORT_REASONS["fork"]
    return ""


def mac_mode_for_run(run: dict, secrets: Mapping[str, bool]) -> str:
    """The mode of the macOS checks (decision 0233)."""
    if mac_report_reason(run):
        return REPORT
    return NOT_CONFIGURED if missing_secrets(secrets, MAC_SIGNING_SECRETS) else ENFORCE


def exec_ok(run: dict) -> bool:
    """Binaries of a build are run only when they were built from this repository
    (never a fork pull request, decision 0141)."""
    head = (run.get("head_repository") or {}).get("full_name")
    return head is not None and head == run["repository"]["full_name"]


def build_modes(build_mode: str, secrets: Mapping[str, bool], repository: str = "") -> tuple[str, str]:
    """(Windows mode, macOS mode) of a Cosmyx build run (decision 0252): dev
    signs macOS only, release signs both. Raises ValueError on another mode."""
    if build_mode not in BUILD_MODES:
        raise ValueError(f"unknown build mode {build_mode!r}: use {' or '.join(BUILD_MODES)}")
    if repository == UPSTREAM_REPOSITORY:
        return REPORT, REPORT
    mac = NOT_CONFIGURED if missing_secrets(secrets, MAC_SIGNING_SECRETS) else ENFORCE
    if build_mode == "dev":
        return UNSIGNED_BY_DESIGN, mac
    return (NOT_CONFIGURED if missing_secrets(secrets) else ENFORCE), mac


def release_unsigned_reason(build_mode: str, os_name: str, secrets: Mapping[str, bool]) -> str:
    """Why a release build of this OS is not signed, or '' when it is (or
    need not be). A release ships signed packages only."""
    if build_mode != "release":
        return ""
    names = {"windows": SIGNING_SECRETS, "macos": MAC_SIGNING_SECRETS}.get(os_name)
    if not names:
        return ""
    missing = missing_secrets(secrets, names)
    if not missing:
        return ""
    return f"a release build is signed, but these secrets are not set: {', '.join(missing)}"
