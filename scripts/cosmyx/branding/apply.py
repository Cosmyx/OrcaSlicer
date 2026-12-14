"""Apply and revert the Cosmyx branding on a checked-out tree.

Apply order (frozen contract): pre-guards, overlay, colours, product name,
post-guards, then the report (`build/cosmyx/branding-report.json`, and the
GitHub step summary with `--ci`).

- Nothing is written when a pre-guard fails. On an applied tree, the guards
  that read only the tables and the git index (G6, G7) run before the
  previous apply is reverted; the others need the unbranded tree and run
  after it, and a refusal from them writes the previous branded bytes back,
  so a refused apply leaves the tree as it found it.
- Every file is backed up under `build/cosmyx/branding-state/` before its
  first write, so `revert` restores the exact bytes (and deletes the files
  the overlay created). A stage failure of any kind (a plugin bug included)
  or a post-guard failure reverts at once and is written in the report.
- `revert` updates the state after each file, so an interrupted revert is
  resumed by running it again.
- Applying an applied tree reverts it first, so apply is idempotent.
- Every finding is listed in the report and the step summary of every
  build. A row skipped because the tree lacks its target (an image `dest`, a
  text row's file or text) is info. A new OrcaSlicer image without a row and
  a text row found with another count are a warning on a development build
  and an error that refuses a release build (`release_level`). A malformed
  table is an error on every build.
- Text rows are triaged again right before each stage applies them, on the
  files as the earlier stages left them (`apply_rows`): a row not applied
  then is reported, and a row an earlier stage changed is at release level.
  An error found there refuses the build and puts the tree back as found.

Stages:

- overlay: `overlay.apply`: every row with a `src` copies it over its `dest`
  when the tree has it, and is skipped (and reported) when it does not.
- colours: active when `colours.json` exists. Its `literals` text rows found
  with their exact count are applied with `textpatch`, then the optional
  plugin `colours.py` runs when it is present.
- product name: active when `product-name/*.json` exists. The `patches` text
  rows found with their exact count are applied with `textpatch`, then the
  optional plugin `product_name/` runs when it is present.

A plugin is a module of this package exposing
`apply(ctx, backup) -> dict` (it calls `backup(path)` before writing any file
and returns what goes in the report) and `guards(ctx, phase) -> list[Finding]`.
"""

from __future__ import annotations

import importlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from . import (
    COLOURS_FILE,
    DEFAULT_FAMILY,
    DEFAULT_IGNORE,
    GROUPS,
    PRODUCT_NAME_DIR,
    REPORT_FILE,
    STATE_DIR,
    BrandingError,
    Finding,
    check_relative,
    dump_json,
    errors,
    git_command,
    git_env,
    load_json,
    ref_kind,
    repo_path,
    write_text,
)
from . import guards, overlay, textpatch
from . import manifest as manifest_module

PACKAGE_DIR = Path(__file__).resolve().parent
PRODUCT_NAME_TABLES = ("rename", "allowlist", "patches")
PLUGINS = {"colours": "colours", "product_name": "product_name"}


class Context:
    """Everything a stage or a guard reads: the tree, the tables, the policy."""

    def __init__(self, root: Path, env: dict | None = None, plugins: dict | None = None):
        self.root = root
        self.kind = ref_kind(env)
        # An unreadable or malformed image table is reported by G6
        # (manifest.validate); the image guards and the report then see no rows.
        try:
            self.manifest = manifest_module.load(root)
            self.manifest_ok = not manifest_module.validate(root)
        except BrandingError:
            self.manifest_ok = False
        if not self.manifest_ok:
            self.manifest = manifest_module.Manifest({group: [] for group in GROUPS})
        self.table_problems: list = []
        self.colours = self._load_colours()
        self.product_name = self._load_product_name()
        self.plugins = load_plugins() if plugins is None else plugins
        self.snapshot: dict = {}
        # Findings of the stages themselves (`apply_rows`).
        self.stage_findings: list = []
        # Pre-guard findings of the text rows the stages triaged again.
        self.superseded: list = []

    def _load_colours(self):
        path = repo_path(self.root, COLOURS_FILE)
        if not path.is_file():
            return None
        try:
            data = load_json(path)
        except BrandingError as error:
            self.table_problems.append((COLOURS_FILE, str(error)))
            return {}
        if not isinstance(data, dict):
            self.table_problems.append((COLOURS_FILE, "must be a JSON object"))
            return {}
        return data

    def _load_product_name(self):
        tables = {}
        present = False
        for name in PRODUCT_NAME_TABLES:
            relative = f"{PRODUCT_NAME_DIR}/{name}.json"
            path = repo_path(self.root, relative)
            tables[name] = []
            if not path.is_file():
                continue
            present = True
            try:
                data = load_json(path)
            except BrandingError as error:
                self.table_problems.append((relative, str(error)))
                continue
            if not isinstance(data, dict) or data.get("schema") != 1 or not isinstance(data.get("rows"), list):
                self.table_problems.append((relative, 'expected {"schema": 1, "rows": [...]}'))
                continue
            tables[name] = data["rows"]
        return tables if present else None

    def family(self):
        colours = self.colours or {}
        return colours.get("family") or DEFAULT_FAMILY, tuple(colours.get("ignore") or DEFAULT_IGNORE)


def load_plugins() -> dict:
    """The optional stage modules present in this package."""
    found = {}
    for key, name in PLUGINS.items():
        if (PACKAGE_DIR / f"{name}.py").is_file() or (PACKAGE_DIR / name / "__init__.py").is_file():
            found[key] = [importlib.import_module(f"{__package__}.{name}")]
        else:
            found[key] = []
    return found


# ---------------------------------------------------------------- state


class State:
    """Backups of every file the branding wrote, for an exact revert."""

    def __init__(self, root: Path):
        self.root = root
        self.dir = repo_path(root, STATE_DIR)
        self.file = self.dir / "state.json"
        self.files: dict = {}
        if self.file.is_file():
            self.files = self._load()

    def _load(self) -> dict:
        """The `files` of the state file, checked to be the shape `save`
        writes: `{"schema": 1, "files": {path: {"created": bool}}}`. Any other
        shape is a BrandingError (exit 2) naming the file, never a crash."""

        def malformed(what: str) -> BrandingError:
            return BrandingError(
                f"{STATE_DIR}/state.json is malformed ({what}); check the files the branding wrote out "
                f"again from git, then delete {STATE_DIR}"
            )

        try:
            data = load_json(self.file)
        except BrandingError as error:
            raise malformed(str(error)) from error
        if not isinstance(data, dict) or data.get("schema") != 1:
            raise malformed('expected an object with "schema": 1')
        files = data.get("files")
        if not isinstance(files, dict):
            raise malformed('"files" must be an object')
        for relative, entry in files.items():
            try:
                check_relative(relative)
            except BrandingError as error:
                raise malformed(f"entry {relative!r}: {error}") from None
            if not isinstance(entry, dict) or not isinstance(entry.get("created"), bool):
                raise malformed(f'entry {relative!r} must be {{"created": true or false}}')
        return files

    @property
    def active(self) -> bool:
        return self.file.is_file()

    def backup_path(self, relative: str) -> Path:
        return self.dir.joinpath("backup", *relative.split("/"))

    def save(self) -> None:
        write_text(self.file, dump_json({"schema": 1, "files": dict(sorted(self.files.items()))}))

    def backup(self, relative: str) -> None:
        if relative in self.files:
            return
        source = repo_path(self.root, relative)
        created = not source.exists()
        if not created:
            destination = self.backup_path(relative)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
        self.files[relative] = {"created": created}
        self.save()

    def capture(self) -> tuple:
        """({relative path: bytes, or None when absent} of every recorded
        file, as the branding left it, and the ones among them whose
        skip-worktree bit is set), for `put_back`."""
        captured = {}
        for relative in sorted(self.files):
            path = repo_path(self.root, relative)
            captured[relative] = path.read_bytes() if path.is_file() else None
        return captured, skip_worktree_paths(self.root, captured)

    def put_back(self, captured: tuple) -> None:
        """Write the `capture`d branded bytes again over a restored tree,
        backing each file up first, so the state is the one capture saw.
        The skip-worktree bits the restore cleared are set again, so a tree
        the CI hid stays hidden (`git diff` clean, `worktree_clean.py show`
        still lists the files)."""
        captured, hidden = captured
        for relative, data in sorted(captured.items()):
            self.backup(relative)
            path = repo_path(self.root, relative)
            if data is None:
                if path.exists():
                    path.unlink()
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
        set_skip_worktree(self.root, hidden, True)

    def restore(self) -> list[str]:
        """Put back every recorded file. The state is saved after each file
        and a backup is deleted only once the state no longer lists it, so an
        interrupted restore leaves a state the next restore completes."""
        restored = []
        try:
            for relative, entry in sorted(self.files.items()):
                target = repo_path(self.root, relative)
                backup = self.backup_path(relative)
                if entry.get("created"):
                    if target.exists():
                        target.unlink()
                elif backup.is_file():
                    shutil.copy2(backup, target)
                else:
                    # Left by an older interrupted revert that deleted the
                    # backup before updating the state: already restored.
                    print(f"warning: {relative}: no backup left, taken as already restored", file=sys.stderr)
                del self.files[relative]
                self.save()
                if backup.is_file():
                    backup.unlink()
                restored.append(relative)
        finally:
            clear_skip_worktree(self.root, restored)
        # The folders are emptied, never removed: on a network share a folder
        # removed and recreated at once can fail.
        if self.file.is_file():
            self.file.unlink()
        self.files = {}
        return restored


def in_git(root: Path) -> bool:
    return any((folder / ".git").exists() for folder in (root, *root.parents))


def skip_worktree_paths(root: Path, paths) -> list[str]:
    """The `paths` whose skip-worktree bit is set (the CI hide step sets it
    on the branded files). Outside a git checkout, none; a failing git call
    is reported on stderr and gives none."""
    if not paths or not in_git(root):
        return []
    wanted = {path.encode("utf-8", "surrogateescape") for path in paths}
    listing = subprocess.run(
        git_command(root, "ls-files", "-v", "-z"),
        env=git_env(),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if listing.returncode != 0:
        warn_git_failure("ls-files -v", listing)
        return []
    return [
        entry[2:].decode("utf-8", "surrogateescape")
        for entry in listing.stdout.split(b"\0")
        if entry.startswith(b"S ") and entry[2:] in wanted
    ]


def set_skip_worktree(root: Path, paths, hidden: bool) -> None:
    """Set (`hidden`) or drop the skip-worktree bit of `paths`."""
    if not paths:
        return
    flag = "--skip-worktree" if hidden else "--no-skip-worktree"
    update = subprocess.run(
        git_command(root, "update-index", flag, "-z", "--stdin"),
        env=git_env(),
        input=b"\0".join(path.encode("utf-8", "surrogateescape") for path in paths) + b"\0",
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        check=False,
    )
    if update.returncode != 0:
        warn_git_failure(f"update-index {flag}", update)


def clear_skip_worktree(root: Path, paths: list) -> None:
    """Drop the skip-worktree bit the CI hide step may have set on `paths`.

    Outside a git checkout, or for files git does not track, nothing happens.
    Inside one, a failing git call (for example a workspace git rejects as
    owned by another user) is reported on stderr with git's own message, and
    the bits stay set.
    """
    set_skip_worktree(root, skip_worktree_paths(root, paths), False)


def warn_git_failure(command: str, process: subprocess.CompletedProcess) -> None:
    message = (process.stderr or b"").decode("utf-8", "replace").strip() or f"exit code {process.returncode}"
    print(f"warning: git {command} failed, skip-worktree bits left as they are: {message}", file=sys.stderr)


# ---------------------------------------------------------------- stages


def stage_overlay(ctx: Context, state: State) -> dict:
    return overlay.apply(ctx.root, ctx.manifest, state.backup)


def apply_rows(ctx: Context, state: State, guard: str, patches: list) -> list[str]:
    """Apply the text rows `patches` on the files as the earlier stages left
    them. Each row is triaged again there; a row not applied is reported in
    `ctx.stage_findings` by the pre-guard rule (`textpatch.findings`), so
    none is dropped silently. These findings supersede the pre-guard ones of
    the same table (`ctx.superseded`): a row an earlier stage made applicable
    is applied and keeps no finding."""
    triaged = textpatch.triage(ctx.root, patches)
    ctx.stage_findings += textpatch.findings(guard, ctx.kind, triaged, ctx.snapshot.get(f"applicable_{guard}", frozenset()))
    ctx.superseded += ctx.snapshot.get(f"row_findings_{guard}", [])
    return textpatch.apply(ctx.root, triaged.applicable, state.backup)


def stage_colours(ctx: Context, state: State) -> dict:
    if ctx.colours is None:
        return {"active": False}
    literals = [textpatch.normalise(row) for row in ctx.colours.get("literals", [])]
    report = {"active": True, "literals": apply_rows(ctx, state, "G5", literals)}
    for plugin in ctx.plugins.get("colours", []):
        report["plugin"] = plugin.apply(ctx, state.backup)
    return report


def stage_product_name(ctx: Context, state: State) -> dict:
    if ctx.product_name is None:
        return {"active": False}
    patches = [textpatch.normalise(row) for row in ctx.product_name.get("patches", [])]
    report = {"active": True, "patches": apply_rows(ctx, state, "G8", patches)}
    for plugin in ctx.plugins.get("product_name", []):
        report["plugin"] = plugin.apply(ctx, state.backup)
    return report


STAGES = (("overlay", stage_overlay), ("colours", stage_colours), ("product_name", stage_product_name))


# ---------------------------------------------------------------- pipeline


def image_counts(ctx: Context) -> dict:
    """Per group: rows, rows whose Cosmyx image replaces the target, rows
    skipped because the tree lacks the target, and OrcaSlicer images kept."""
    pairs, skipped = overlay.plan(ctx.root, ctx.manifest)
    replace, skipped = {dest for dest, _ in pairs}, set(skipped)
    counts = {}
    for group in GROUPS:
        paths = [row["dest"] for row in ctx.manifest.groups.get(group, [])]
        replaced = sum(1 for path in paths if path in replace)
        skip = sum(1 for path in paths if path in skipped)
        counts[group] = {"rows": len(paths), "replaced": replaced, "skipped": skip, "kept": len(paths) - replaced - skip}
    return counts


def apply(root: Path, ci: bool = False, env: dict | None = None, out=print, plugins: dict | None = None) -> int:
    """Brand the tree. Returns 0 when applied, 1 when refused or failed."""
    # Resolve the build kind first: a refused COSMYX_BRAND_MODE must fail
    # before the restore below rewrites a branded tree.
    ref_kind(env)
    state = State(root)
    # The guards that read only the tables and the index run before the
    # restore: a refusal they cause leaves a branded tree as it is.
    ctx = Context(root, env, plugins)
    findings = guards.run(ctx, "pre", guards.TREE_INDEPENDENT)
    stages: dict = {}
    if errors(findings):
        write_report(root, ctx, "refused", stages, findings, ci, env, out)
        return 1
    branded = state.capture()
    if state.active:
        state.restore()
    # The other pre-guards need the unbranded tree.
    ctx = Context(root, env, plugins)
    findings += guards.run(ctx, "pre", [guard for guard in guards.GUARDS if guard not in guards.TREE_INDEPENDENT])
    result = "applied"
    if errors(findings):
        result = "refused"
        # Put the previous branding back, so a refused apply leaves the tree
        # as it found it.
        state.put_back(branded)
    else:
        try:
            for name, stage in STAGES:
                stages[name] = stage(ctx, state)
        except (BrandingError, OSError) as error:
            findings.append(Finding("apply", "error", "", str(error)))
            result = "failed"
        except Exception as error:  # noqa: BLE001 - a stage bug must still revert
            findings.append(Finding("apply", "error", "", f"stage {name} failed: {type(error).__name__}: {error}"))
            result = "failed"
        # The rows of a table the stages applied are reported as the stage
        # found them, not as the pre-guards did. Each row keeps its own
        # finding: the superseded ones are dropped by identity (the very
        # objects the pre-guards returned), not by value, so two rows whose
        # findings read the same are both listed, as `check` lists them.
        superseded = {id(finding) for finding in ctx.superseded}
        findings = [finding for finding in findings if id(finding) not in superseded]
        findings += ctx.stage_findings
        if result == "applied" and errors(findings):
            # A release-level row found at apply time refuses the build.
            result = "refused"
        if result == "applied":
            findings += guards.run(ctx, "post")
            if errors(findings):
                result = "failed"
        if result != "applied":
            state.restore()
        if result == "refused":
            # As for a pre-guard refusal: the tree is left as apply found it.
            state.put_back(branded)
    write_report(root, ctx, result, stages, findings, ci, env, out)
    return 0 if result == "applied" else 1


def revert(root: Path) -> list[str]:
    return State(root).restore()


def check(root: Path, env: dict | None = None, plugins: dict | None = None) -> list[Finding]:
    """Guards on the current tree: post-guards when it is branded, else pre."""
    ctx = Context(root, env, plugins)
    return guards.run(ctx, "post" if State(root).active else "pre")


def write_report(root, ctx, result, stages, findings, ci, env, out) -> None:
    report = {
        "schema": 1,
        "result": result,
        "kind": ctx.kind,
        "counts": image_counts(ctx),
        "new_orca_images": guards.new_orca_images(ctx),
        # Listed even when apply is refused and no stage ran.
        "skipped_rows": overlay.plan(ctx.root, ctx.manifest)[1],
        "stages": stages,
        "findings": [finding.as_dict() for finding in findings],
    }
    write_text(repo_path(root, REPORT_FILE), json.dumps(report, indent=2, sort_keys=True) + "\n")
    for finding in findings:
        if ci and finding.level in ("error", "warning"):
            out(annotation(finding))
        elif ci:
            # A plain log line: escaped too, so a multi-line message never
            # puts a line of its own, possibly a `::` command, in the log.
            out(workflow_data(str(finding)))
        else:
            out(str(finding))
    out(f"Branding {result} ({build_label(report)}): {summary_line(report)}")
    environment = os.environ if env is None else env
    summary_file = environment.get("GITHUB_STEP_SUMMARY")
    if ci and summary_file:
        with open(summary_file, "a", encoding="utf-8", newline="\n") as handle:
            handle.write(step_summary(report))


# GitHub workflow commands (`::warning file=<path>::<message>`) read the
# message up to the end of the line and the properties up to `,` or `::`, so
# the engine escapes them as GitHub documents: the data `%`, CR and LF, a
# property value also `:` and `,`. Unescaped, a multi-line message (git's
# own errors are) is cut at its first line, and a later line starting with
# `::` is run as a command of its own.


def workflow_data(text: str) -> str:
    """`text` escaped as the data of a workflow command."""
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def workflow_property(text: str) -> str:
    """`text` escaped as a property value of a workflow command."""
    return workflow_data(text).replace(":", "%3A").replace(",", "%2C")


def annotation(finding: Finding) -> str:
    """The `::error` or `::warning` command of a finding, its file property
    set when the finding names a path below a folder."""
    properties = f" file={workflow_property(finding.path)}" if "/" in finding.path else ""
    return f"::{finding.level}{properties}::{workflow_data(f'{finding.guard} {finding.path} {finding.message}')}"


# The step summary is Markdown: a message must not break its layout. A path
# is a code span; a one-line message is text with `&`, `<` and `>` escaped,
# so no HTML tag in it opens a block; a multi-line message is a fenced code
# block under its bullet, shown as is.


def backtick_fence(text: str, least: int) -> str:
    """A run of backticks longer than any in `text`, at least `least` long."""
    return "`" * max(least, max((len(run) for run in re.findall(r"`+", text)), default=0) + 1)


def markdown_code(text: str) -> str:
    """`text` as a Markdown code span."""
    fence = backtick_fence(text, 1)
    padding = " " if text.startswith("`") or text.endswith("`") else ""
    return f"{fence}{padding}{text}{padding}{fence}"


def markdown_finding(item: dict) -> list[str]:
    """The step summary lines of a report finding."""
    head = f"- {item['level']} {item['guard']} {markdown_code(item['path'])}"
    message = item["message"].replace("\r\n", "\n").replace("\r", "\n")
    if "\n" not in message:
        return [f"{head} {message.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')}"]
    fence = backtick_fence(message, 3)
    return [head, "", f"  {fence}text", *(f"  {line}" for line in message.split("\n")), f"  {fence}", ""]


def build_label(report: dict) -> str:
    return f"{report['kind']} build"


def summary_line(report: dict) -> str:
    overlay_report = report["stages"].get("overlay", {})
    written = len(overlay_report.get("written", []))
    skipped = len(report["skipped_rows"])
    new = len(report["new_orca_images"])
    errors_count = sum(1 for item in report["findings"] if item["level"] == "error")
    warnings_count = sum(1 for item in report["findings"] if item["level"] == "warning")
    return (
        f"{written} image(s) replaced, {skipped} skipped, {new} new OrcaSlicer image(s), "
        f"{errors_count} error(s), {warnings_count} warning(s)"
    )


def step_summary(report: dict) -> str:
    lines = [f"### Cosmyx branding: {report['result']} ({build_label(report)})", ""]
    lines += ["| Group | Rows | Replaced | Kept | Skipped |", "|---|---|---|---|---|"]
    for group, counts in report["counts"].items():
        lines.append(f"| {group} | {counts['rows']} | {counts['replaced']} | {counts['kept']} | {counts['skipped']} |")
    lines += ["", summary_line(report), ""]
    if report["new_orca_images"]:
        lines += ["#### New OrcaSlicer images (no row in the branding tables)", ""]
        lines += [f"- {markdown_code(path)}" for path in report["new_orca_images"]]
        lines.append("")
    for item in report["findings"]:
        if item["guard"] != "G4":
            lines += markdown_finding(item)
    return "\n".join(lines) + "\n\n"
