"""Guards G3-G8, run before (`pre`) and after (`post`) apply.

Every finding is listed in the report of every build. Levels: `info` never
fails; `release_level(kind)` is a warning on a development build and an error
on a release build; `error` fails every build.

- G3 skipped: a row with a `src` whose `dest` the tree lacks is skipped
  (info, pre: expected when the Cosmyx tables are newer than the OrcaSlicer
  base being built).
- G4 new OrcaSlicer images: a teal SVG under resources/images or
  resources/web, or a branding image, that has no row (release_level, pre).
  A row without `src` (an OrcaSlicer image kept on purpose) is never a
  finding.
- G5 colours: the colours.json `literals` text rows (textpatch.findings: a
  stale row is info, another count is release_level) (pre); no teal colour
  left in the colour scopes unless allow-listed with its exact count
  (release_level, post). Inactive until colours.json exists.
- G6 tables: the image tables and every other table can be read and are well
  formed, every `src` exists, is no symlink and has the extension of its
  `dest` (error).
- G7 upstream stays Orca: no palette colour and no "CosmoSlice" in the
  committed (index) content of tracked files outside the Cosmyx paths (pre),
  except allow-listed palette rows and lines carrying the Cosmyx hand-edit
  marker (a `# Cosmyx` or `// Cosmyx` comment, see `is_marked`). Build-time
  edits of the working tree are not committed content and are not read.
- G8 product name: the patches.json text rows (textpatch.findings) (pre),
  and the lines naming SLIC3R_APP_KEY in the patched files are unchanged
  (error, post). Inactive until product-name/patches.json exists.

Optional stage plugins (`colours`, `product_name`) may expose
`guards(ctx, phase) -> list[Finding]`; G5 and G8 append their findings.
"""

from __future__ import annotations

import fnmatch
import re
import subprocess
from pathlib import Path

from . import (
    COLOURS_FILE,
    PRODUCT_NAME_DIR,
    Finding,
    BrandingError,
    release_level,
    find_hexes,
    in_family,
    is_cosmyx_path,
    portable_problem,
    git_command,
    git_env,
    repo_path,
    to_lf,
    readable_tree_file,
    tree_files,
)
from . import manifest as manifest_module
from . import overlay as overlay_module
from . import textpatch

PHASES = ("pre", "post")
APP_KEY = "SLIC3R_APP_KEY"


# ---------------------------------------------------------------- G3 / G4


def g3_skipped(ctx, phase: str) -> list[Finding]:
    if phase != "pre":
        return []
    return [
        Finding("G3", "info", path, "dest not in this tree; Cosmyx image skipped")
        for path in overlay_module.plan(ctx.root, ctx.manifest)[1]
    ]


def new_orca_images(ctx) -> list[str]:
    """OrcaSlicer images that look like brand images but have no row (none
    when the image tables cannot be read: G6 reports that)."""
    if not ctx.manifest_ok:
        return []
    rows = set(ctx.manifest.by_dest())
    family, ignore = ctx.family()
    return sorted(path for path in manifest_module.discover(ctx.root, family, ignore) if path not in rows)


def g4_new_orca_images(ctx, phase: str) -> list[Finding]:
    if phase != "pre" or not ctx.manifest_ok:
        return []
    level = release_level(ctx.kind)
    return [Finding("G4", level, path, "new OrcaSlicer image without a row; kept as is (just brand-sync)") for path in new_orca_images(ctx)]


# ---------------------------------------------------------------- G5


def patch_findings(ctx, guard: str, patches: list) -> list[Finding]:
    """Stale text rows (info) and count mismatches (release_level). The
    positions of the rows found applicable, and these findings, are kept in
    `ctx.snapshot` for the apply-time triage (`apply.apply_rows`), which
    replaces the findings with the ones of the rows as they were applied."""
    triaged = textpatch.triage(ctx.root, patches)
    found = textpatch.findings(guard, ctx.kind, triaged)
    ctx.snapshot[f"applicable_{guard}"] = frozenset(triaged.applicable_at)
    ctx.snapshot[f"row_findings_{guard}"] = found
    return found


_GLOB_CHARS = frozenset("*?[")


def scope_problem(pattern) -> str:
    """Why a colours.json `scopes` pattern is not usable, or "". The parts
    holding no glob character name a literal path, so they follow the table
    path rules (`check_relative`); a glob part is matched as written."""
    if not isinstance(pattern, str) or not pattern.removeprefix("!"):
        return f"scope must be a non-empty string: {pattern!r}"
    body = pattern.removeprefix("!")
    if "\\" in body:
        return f"scope must use forward slashes: {pattern}"
    if body.startswith("/") or re.match(r"^[A-Za-z]:", body):
        return f"scope must be relative to the repository root: {pattern}"
    for part in body.split("/"):
        if part in ("", ".", ".."):
            return f"scope must not contain empty, '.' or '..' parts: {pattern}"
        problem = "" if _GLOB_CHARS & set(part) else portable_problem(part)
        if problem:
            return f"scope is not portable to every OS ({part!r} {problem}): {pattern}"
    return ""


def scope_problems(ctx) -> list[str]:
    patterns = (ctx.colours or {}).get("scopes", [])
    if not isinstance(patterns, list):
        return ["scopes must be a list"]
    return [problem for problem in map(scope_problem, patterns) if problem]


def scope_files(root: Path, patterns: list) -> list[str]:
    """Files matched by colours.json `scopes`: fnmatch globs, `!` excludes.
    Malformed patterns are left out (G6 reports them), and no `.git` folder
    is walked nor any file read through a symlink (`readable_tree_file`)."""
    if not isinstance(patterns, list):
        return []
    usable = [pattern for pattern in patterns if not scope_problem(pattern)]
    includes = [pattern for pattern in usable if not pattern.startswith("!")]
    excludes = [pattern[1:] for pattern in usable if pattern.startswith("!")]
    found = set()
    for pattern in includes:
        # Walk from the literal folders before the first glob part.
        parts = pattern.split("/")
        literal = 0
        while literal < len(parts) - 1 and not _GLOB_CHARS & set(parts[literal]):
            literal += 1
        base = root.joinpath(*parts[:literal])
        if not _GLOB_CHARS & set(pattern):
            candidates = [pattern] if readable_tree_file(root, pattern) else []
        elif base.is_dir():
            candidates = tree_files(root, base)
        else:
            continue
        for relative in candidates:
            if fnmatch.fnmatchcase(relative, pattern) and not any(fnmatch.fnmatchcase(relative, ex) for ex in excludes):
                found.add(relative)
    return sorted(found)


def colour_literals(ctx) -> list:
    return [textpatch.normalise(row) for row in (ctx.colours or {}).get("literals", [])]


def residue(ctx) -> dict:
    """{(file, colour): count} of teal colours left in the colour scopes."""
    family, ignore = ctx.family()
    result = {}
    for relative in scope_files(ctx.root, (ctx.colours or {}).get("scopes", [])):
        # Read only: a scope may hold files no table row may write, such as .gitignore.
        text = ctx.root.joinpath(*relative.split("/")).read_bytes().decode("utf-8", "replace")
        for colour in find_hexes(text):
            if in_family(colour, family, ignore):
                result[(relative, colour)] = result.get((relative, colour), 0) + 1
    return result


def allow_residue_problems(ctx) -> list[str]:
    """Rows of colours.json `allow_residue` that are not well formed."""
    rows = (ctx.colours or {}).get("allow_residue", [])
    if not isinstance(rows, list):
        return ["allow_residue must be a list"]
    problems = []
    for row in rows:
        if not isinstance(row, dict):
            problems.append(f"allow_residue row is not an object: {row!r}")
            continue
        count = row.get("count")
        if not isinstance(row.get("file"), str) or not row["file"]:
            problems.append(f"allow_residue row {row!r}: file must be a non-empty string")
        elif not isinstance(row.get("match"), str) or not row["match"]:
            problems.append(f"allow_residue row {row!r}: match must be a non-empty string")
        elif not isinstance(count, int) or isinstance(count, bool) or count < 1:
            problems.append(f"allow_residue row {row!r}: count must be a positive integer")
        elif not isinstance(row.get("reason"), str) or not row["reason"].strip():
            problems.append(f"allow_residue row {row!r}: reason must be given")
    return problems


def allowed(ctx) -> dict:
    """{(file, match uppercased): count} from colours.json `allow_residue`.
    Malformed rows are left out; G6 reports them."""
    rows = (ctx.colours or {}).get("allow_residue", [])
    if not isinstance(rows, list):
        return {}
    return {
        (row["file"], row["match"].upper()): row["count"]
        for row in rows
        if isinstance(row, dict)
        and isinstance(row.get("file"), str)
        and isinstance(row.get("match"), str)
        and isinstance(row.get("count"), int)
        and not isinstance(row.get("count"), bool)
    }


def g5_colours(ctx, phase: str) -> list[Finding]:
    if ctx.colours is None:
        return []
    findings = []
    if phase == "pre":
        try:
            literals = colour_literals(ctx)
        except BrandingError as error:
            return [Finding("G5", "error", COLOURS_FILE, str(error))]
        findings += patch_findings(ctx, "G5", literals)
    else:
        permits = allowed(ctx)
        for (relative, colour), count in sorted(residue(ctx).items()):
            if permits.get((relative, colour)) != count:
                findings.append(Finding("G5", release_level(ctx.kind), relative, f"teal {colour} left {count} time(s) after apply"))
    for plugin in ctx.plugins.get("colours", []):
        findings += list(plugin.guards(ctx, phase))
    return findings


# ---------------------------------------------------------------- G6


def g6_tables(ctx, phase: str) -> list[Finding]:
    findings = [Finding("G6", "error", "", problem) for problem in manifest_module.validate(ctx.root)]
    unreadable = {name for name, _ in ctx.table_problems}
    if ctx.colours is not None and COLOURS_FILE not in unreadable:
        if ctx.colours.get("schema") != 1:
            findings.append(Finding("G6", "error", COLOURS_FILE, "schema must be 1"))
        findings += [Finding("G6", "error", COLOURS_FILE, problem) for problem in allow_residue_problems(ctx)]
        findings += [Finding("G6", "error", COLOURS_FILE, problem) for problem in scope_problems(ctx)]
    for name, problem in ctx.table_problems:
        findings.append(Finding("G6", "error", name, problem))
    return findings


# ---------------------------------------------------------------- G7


def palette(ctx) -> list[str]:
    value = (ctx.colours or {}).get("palette") or []
    values = value.values() if isinstance(value, dict) else value
    return sorted({str(item).upper() for item in values if isinstance(item, str) and item.startswith("#")})


def run_git(root: Path, *args: str, stdin: bytes | None = None) -> tuple:
    """(stdout, "") of a git call that exits 0 or 1, else (None, git's error
    message). A git program that cannot be run at all is such an error."""
    try:
        process = subprocess.run(
            git_command(root, *args),
            env=git_env(),
            input=stdin,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
    except OSError as error:
        return None, f"cannot run git: {error}"
    if process.returncode not in (0, 1):
        message = process.stderr.decode("utf-8", "replace").strip()
        return None, message or f"exit code {process.returncode}"
    return process.stdout, ""


def git_grep(root: Path, needle: str) -> tuple:
    """([path], "") of the tracked text files whose committed (index) content
    holds `needle` in any case, or (None, git's error message) when git cannot
    search the tree (outside git, or a workspace git rejects as owned by
    another user).

    `--cached` reads the index, not the working tree: build-time edits of
    tracked files (the translation catalogues the CI copies in, a branded
    tree) are not what is committed. `-l -z` prints each path NUL-terminated
    as stored, so a path holding a non-ASCII character, a quote, a tab, a
    colon or a newline comes back exactly and matches the Cosmyx paths and
    the allow-list. Paths are relative to `root`."""
    output, error = run_git(root, "grep", "--cached", "-I", "-F", "-i", "-l", "-z", "-e", needle)
    if output is None:
        return None, error
    return [item.decode("utf-8", "surrogateescape") for item in output.split(b"\0") if item], ""


def index_blobs(root: Path) -> tuple:
    """({path: blob id} of every file the index tracks under `root`, ""), or
    (None, git's error message). Paths are relative to `root`."""
    listing, error = run_git(root, "ls-files", "-s", "-z")
    if listing is None:
        return None, error
    blobs = {}
    for entry in listing.split(b"\0"):
        if b"\t" not in entry:
            continue
        info, raw_path = entry.split(b"\t", 1)
        blobs.setdefault(raw_path.decode("utf-8", "surrogateescape"), info.split()[1])
    return blobs, ""


def index_texts(root: Path, blobs: dict, paths) -> tuple:
    """({path: LF text} of the committed (index) content of `paths`, ""), or
    (None, git's error message). `blobs` maps each path to its blob
    (`index_blobs`); one `cat-file --batch` reads them all."""
    order = sorted(path for path in set(paths) if path in blobs)
    if not order:
        return {}, ""
    output, error = run_git(root, "cat-file", "--batch", stdin=b"".join(blobs[path] + b"\n" for path in order))
    if output is None:
        return None, error
    texts = {}
    position = 0
    for path in order:
        header_end = output.index(b"\n", position)
        header = output[position:header_end].split()
        if len(header) != 3:
            return None, f"cat-file: unexpected header {output[position:header_end]!r}"
        size = int(header[2])
        data = output[header_end + 1 : header_end + 1 + size]
        texts[path] = to_lf(data).decode("utf-8", "replace")
        position = header_end + 1 + size + 1
    return texts, ""


# The Cosmyx hand-edit marker: a `#` or `//` comment opening with the word
# Cosmyx, at the start of the line or after a blank (`# Cosmyx`,
# `// Cosmyx: why`). A `//` glued to other text (a URL) is not one.
HAND_EDIT_MARKER = re.compile(r"(?:^|(?<=\s))(?:#|//)\s*Cosmyx(?![\w-])")


def is_marked(line: str) -> bool:
    """Whether `line` carries the Cosmyx hand-edit marker as a comment. A
    marker counts only where the text before it closes every double and
    single quote it opens: one inside a string literal, or after an unclosed
    quote, does not mark the line. A line this cannot tell (an apostrophe
    before the marker) stays counted, which is the safe side."""
    for match in HAND_EDIT_MARKER.finditer(line):
        before = line[: match.start()]
        if before.count('"') % 2 == 0 and before.count("'") % 2 == 0:
            return True
    return False


def occurrences(text: str, needle: str) -> int:
    """How many times `needle` occurs in `text`, in any case, leaving out the
    lines that carry the Cosmyx hand-edit marker (`is_marked`): a palette
    colour by the hex rule G5 counts with (`find_hexes`), the product name as
    an ASCII case-insensitive substring, as `git grep -i` finds it."""
    text = "\n".join(line for line in text.split("\n") if not is_marked(line))
    if needle.startswith("#"):
        return find_hexes(text).count(needle.upper())
    return len(re.findall(re.escape(needle), text, re.IGNORECASE | re.ASCII))


def g7_upstream_stays_orca(ctx, phase: str) -> list[Finding]:
    """No CosmoSlice name or palette colour, in any case, committed in an
    upstream-owned file outside the lines marked as Cosmyx hand edits. When G7 cannot check (no git program, no git
    checkout, a root the index does not track, a failing git call), the
    finding is at release level: a release must not ship unchecked."""
    if phase != "pre":
        return []

    def skipped(message: str) -> list[Finding]:
        return [Finding("G7", release_level(ctx.kind), "", f"skipped: {message}")]

    needles = ["CosmoSlice"] + palette(ctx)
    permits = allowed(ctx)
    matches = []
    for needle in needles:
        paths, error = git_grep(ctx.root, needle)
        if paths is None:
            return skipped(f"git grep failed: {error}")
        matches += [(path, needle) for path in paths if not is_cosmyx_path(path)]
    # A tree that is not a checkout of its own but sits, untracked or ignored,
    # inside another repository: git searches the outer index, which tracks
    # nothing under the root, so an empty grep proves nothing.
    blobs, error = index_blobs(ctx.root)
    if blobs is None:
        return skipped(f"git ls-files failed: {error}")
    if not blobs:
        return skipped("no file under the root is tracked by a git checkout")
    texts, error = index_texts(ctx.root, blobs, {path for path, _ in matches})
    if texts is None:
        return skipped(f"git cat-file failed: {error}")
    findings = []
    for path, needle in sorted(matches):
        # An allow-list row permits an exact count of occurrences, as for G5.
        count = occurrences(texts.get(path, ""), needle)
        if count == 0 or permits.get((path, needle.upper())) == count:
            continue
        findings.append(Finding("G7", "error", path, f"tracked upstream file contains {needle} {count} time(s)"))
    return findings


# ---------------------------------------------------------------- G8


def name_patches(ctx) -> list:
    return [textpatch.normalise(row) for row in (ctx.product_name or {}).get("patches", [])]


def app_key_lines(root: Path, files) -> dict:
    lines = {}
    for relative in sorted(set(files)):
        path = repo_path(root, relative)
        if path.is_file():
            text = path.read_bytes().decode("utf-8", "replace")
            lines[relative] = [line for line in text.splitlines() if APP_KEY in line]
    return lines


def g8_product_name(ctx, phase: str) -> list[Finding]:
    if ctx.product_name is None:
        return []
    try:
        patches = name_patches(ctx)
    except BrandingError as error:
        return [Finding("G8", "error", PRODUCT_NAME_DIR, str(error))]
    files = [patch.file for patch in patches]
    findings = []
    if phase == "pre":
        findings += patch_findings(ctx, "G8", patches)
        ctx.snapshot["app_key_lines"] = app_key_lines(ctx.root, files)
    else:
        before = ctx.snapshot.get("app_key_lines")
        if before is not None and app_key_lines(ctx.root, files) != before:
            findings.append(Finding("G8", "error", "", f"a line naming {APP_KEY} changed; the app key must stay"))
    for plugin in ctx.plugins.get("product_name", []):
        findings += list(plugin.guards(ctx, phase))
    return findings


GUARDS = (
    g3_skipped,
    g4_new_orca_images,
    g5_colours,
    g6_tables,
    g7_upstream_stays_orca,
    g8_product_name,
)

# Guards that read only the tables and the git index, never the working tree:
# apply runs them before it reverts a branded tree, so that a refusal they
# cause writes nothing.
TREE_INDEPENDENT = (g6_tables, g7_upstream_stays_orca)


def guard_id(guard) -> str:
    """`G3` for g3_skipped."""
    return guard.__name__.split("_", 1)[0].upper()


def run(ctx, phase: str, only=GUARDS) -> list[Finding]:
    """The findings of every guard in `only` (all by default). A guard that cannot run (a malformed table row,
    an unreadable file, a plugin bug) is an error finding, never an exception,
    so apply refuses and reports instead of crashing."""
    if phase not in PHASES:
        raise ValueError(phase)
    findings = []
    for guard in only:
        try:
            findings += guard(ctx, phase)
        except Exception as error:  # noqa: BLE001 - reported as a finding
            findings.append(Finding(guard_id(guard), "error", "", f"guard failed: {type(error).__name__}: {error}"))
    return findings

