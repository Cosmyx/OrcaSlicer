"""Which Windows signing rules apply to a build run (decisions 0098, 0144, 0232).

The build signs Windows when the 0232 predicate holds: not the upstream
repository, a "Build all" run, not a pull request, not MIXED, on any branch,
and the six Azure secrets are set. Azure Artifact Signing counts every
signature against a monthly quota, so the Cosmyx dev build, pull requests and
MIXED stay unsigned on purpose. The secrets cannot be read back from the build
run, so the check job reads whether they are set itself (they are repository
secrets, the same for both workflows). The checks mirror the predicate:

- enforce: the build was signed, every rule is a failure when broken;
- not-configured: a run that would be signed, but the secrets are not all set,
  so the build is unsigned on purpose; reported with a notice (a failure in
  strict mode);
- unsigned-by-design: a dev build, a pull request or MIXED; every signature
  check is an explicit skip that names this decision, never a silent pass.
  The other Windows checks (payload, names, required set) still apply;
- report: a run of the upstream repository; signatures are reported only.
"""

from __future__ import annotations

from collections.abc import Mapping

UPSTREAM_REPOSITORY = "OrcaSlicer/OrcaSlicer"
BUILD_ALL = "Build all"
DEV_BUILD = "Cosmyx dev build"
UNSIGNED_BRANCH = "MIXED"
ENFORCE, NOT_CONFIGURED, REPORT = "enforce", "not-configured", "report"
UNSIGNED_BY_DESIGN = "unsigned-by-design"
MODES = (ENFORCE, NOT_CONFIGURED, UNSIGNED_BY_DESIGN, REPORT)
NOTICE = "Windows signing not configured (0098): reported, not enforced"
BY_DESIGN_NOTICE = "Windows unsigned by design (dev build / pull request / MIXED, decision 0232)"
SIGNING_SECRETS = (
    "AZURE_CLIENT_ID", "AZURE_TENANT_ID", "AZURE_SUBSCRIPTION_ID",
    "AZURE_TRUSTED_SIGNING_ENDPOINT", "AZURE_CODE_SIGNING_NAME", "AZURE_CERT_PROFILE_NAME",
)
SECRET_ENV_PREFIX = "COSMYX_HAS_"


def secrets_from_env(env: Mapping[str, str]) -> dict[str, bool]:
    """Which signing secrets are set, from COSMYX_HAS_<SECRET>=true|false (the
    workflow writes `secrets.X != ''` there, never the secret itself)."""
    return {name: env.get(SECRET_ENV_PREFIX + name, "").strip().lower() == "true" for name in SIGNING_SECRETS}


def missing_secrets(secrets: Mapping[str, bool]) -> list[str]:
    return [name for name in SIGNING_SECRETS if not secrets.get(name)]


def workflow_of(run: dict) -> str:
    """The workflow name of a build run (the API's `name`)."""
    return run.get("name") or ""


def would_sign(repository: str, event: str, head_branch: str, workflow: str = BUILD_ALL) -> bool:
    """The 0232 predicate without the secrets."""
    return (repository != UPSTREAM_REPOSITORY and workflow == BUILD_ALL and event != "pull_request"
            and head_branch != UNSIGNED_BRANCH)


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


def exec_ok(run: dict) -> bool:
    """Binaries of a build are run only when they were built from this repository
    (never a fork pull request, decision 0141)."""
    head = (run.get("head_repository") or {}).get("full_name")
    return head is not None and head == run["repository"]["full_name"]
