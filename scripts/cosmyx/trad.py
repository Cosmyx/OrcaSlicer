"""Write the Cosmyx translations into the Orca catalogues (decision 0257).

The Cosmyx translations live in cosmyx-src/trad/<lang>.jsonl, one canonical
JSON object per line, so that parallel branches append lines merged by
`merge=union`. At build time each language with entries becomes a small PO
file, merged in front of Orca's catalogue with `msgcat --use-first` (Cosmyx
wins), checked with `msgfmt -c --check-header`, and written to
<out>/<lang>/OrcaSlicer_<lang>.po. No PO parser lives here: gettext does the
merge, this script only writes PO text and slices Orca's header block.

    trad.py check [--root R]            validate every jsonl file, no gettext
    trad.py build --out DIR [--root R]  check, then build each language

Exit codes: 0 ok, 1 failed, 2 usage.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TRAD_DIR = Path("cosmyx-src", "trad")
I18N_DIR = Path("localization", "i18n")
NEW_LANG = re.compile(r"^[a-z]{2,3}(_[A-Z]{2})?$")
PLURAL_FORMS = re.compile(r"^nplurals=(\d+); plural=.+;$")
NPLURALS = re.compile(r'^"Plural-Forms:\s*nplurals\s*=\s*(\d+)', re.M)
FLAGS = {"c-format", "no-c-format", "boost-format"}
TOOLS = ("msgcat", "msgfmt")
INSTALL_HINT = "install GNU gettext (apt install gettext, brew install gettext, or the gettext tools for Windows)"


class TradError(Exception):
    pass


def canonical(obj: dict) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def orca_po(root: Path, lang: str) -> Path:
    return root / I18N_DIR / lang / f"OrcaSlicer_{lang}.po"


def orca_header(path: Path) -> str:
    """Orca's header block, byte for byte: the text up to the first blank line."""
    text = path.read_bytes().decode("utf-8")
    block = text.split("\n\n", 1)[0] + "\n"
    lines = block.splitlines()
    if 'msgid ""' not in lines or sum(line.startswith("msgid ") for line in lines) != 1:
        raise TradError(f"{path}: the first block is not the msgid \"\" header entry")
    return block


def nplurals_of(header: str) -> int | None:
    match = NPLURALS.search(header)
    return int(match.group(1)) if match else None


def is_str(value, allow_empty: bool = False) -> bool:
    return isinstance(value, str) and (allow_empty or value != "")


def check_entry(obj: dict, nplurals: int | None) -> str | None:
    """Return why an entry line is refused, or None when it is valid."""
    keys = set(obj)
    if "msgid" not in obj:
        return "entry needs msgid"
    plural = "msgid_plural" in obj
    allowed = {"msgid", "msgctxt", "comment", "flags"}
    if plural:
        if nplurals is None:
            return "plural entry but the language has no Plural-Forms"
        allowed |= {"msgid_plural"} | {f"msgstr[{i}]" for i in range(nplurals)}
        missing = {f"msgstr[{i}]" for i in range(nplurals)} - keys
        if missing:
            return f"plural entry needs msgstr[0] to msgstr[{nplurals - 1}] (nplurals={nplurals})"
    else:
        allowed.add("msgstr")
        if "msgstr" not in obj:
            return "entry needs msgstr, or msgid_plural with its msgstr[n] forms"
    extra = keys - allowed
    if extra:
        return f"unknown key(s) {', '.join(sorted(extra))}"
    for key in sorted(keys - {"comment", "flags", "msgctxt"}):
        if not is_str(obj[key]):
            return f"{key} must be a non-empty string"
    if "msgctxt" in obj and not is_str(obj["msgctxt"]):
        return "msgctxt must be a non-empty string"
    if "comment" in obj and not is_str(obj["comment"]):
        return "comment must be a non-empty string"
    if "flags" in obj:
        flags = obj["flags"]
        if not isinstance(flags, list) or not flags or not all(isinstance(f, str) for f in flags):
            return "flags must be a non-empty list of strings"
        if flags != sorted(set(flags)) or not set(flags) <= FLAGS:
            return f"flags must be a sorted subset of {', '.join(sorted(FLAGS))}"
    return None


def check_header_line(obj: dict, lang: str) -> str | None:
    header = obj["header"]
    if set(obj) != {"header"} or not isinstance(header, dict) or set(header) != {"Language", "Plural-Forms"}:
        return 'header line must be {"header":{"Language":...,"Plural-Forms":...}}'
    if header["Language"] != lang:
        return f"header Language must be {lang}"
    if not isinstance(header["Plural-Forms"], str) or not PLURAL_FORMS.match(header["Plural-Forms"]):
        return "header Plural-Forms must read nplurals=N; plural=EXPR;"
    return None


def load_language(root: Path, path: Path, orca_langs: list[str]) -> tuple[list[str], list[dict], dict | None]:
    """Validate one jsonl file. Returns (errors, entries, header line)."""
    lang = path.stem
    rel = path.relative_to(root).as_posix()
    if lang not in orca_langs:
        twins = [code for code in orca_langs if code.lower() == lang.lower()]
        if twins:
            return [f"{rel}: language code differs from Orca's {twins[0]} only by case"], [], None
        if not NEW_LANG.match(lang):
            return [f"{rel}: language code must match {NEW_LANG.pattern}"], [], None
    data = path.read_bytes()
    if data.startswith(b"\xef\xbb\xbf"):
        return [f"{rel}: starts with a BOM"], [], None
    if b"\r" in data:
        return [f"{rel}: CR found, lines must end with LF"], [], None
    if data and not data.endswith(b"\n"):
        return [f"{rel}: no final newline"], [], None
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        return [f"{rel}: not UTF-8 ({exc})"], [], None

    errors: list[str] = []
    parsed: list[tuple[int, str, dict]] = []
    for number, line in enumerate(text.split("\n")[:-1] if text else [], start=1):
        where = f"{rel}:{number}"
        if not line:
            errors.append(f"{where}: blank line")
            continue
        try:
            obj = json.loads(line)
        except ValueError as exc:
            errors.append(f"{where}: not JSON ({exc})")
            continue
        if not isinstance(obj, dict):
            errors.append(f"{where}: not a JSON object")
        elif canonical(obj) != line:
            errors.append(f"{where}: not canonical, expected {canonical(obj)}")
        else:
            parsed.append((number, line, obj))

    headers = [(n, line, obj) for n, line, obj in parsed if "header" in obj]
    header = None
    for n, line, obj in headers:
        reason = check_header_line(obj, lang)
        if reason:
            errors.append(f"{rel}:{n}: {reason}")
    if len({line for _, line, _ in headers}) > 1:
        errors.append(f"{rel}:{headers[1][0]}: second header line, differs from line {headers[0][0]}")
    if headers and lang in orca_langs:
        errors.append(f"{rel}:{headers[0][0]}: header line refused, Orca already has {lang}")
    if not headers and lang not in orca_langs and any("header" not in obj for _, _, obj in parsed):
        errors.append(f"{rel}: a language Orca lacks needs a header line")
    if headers and not errors:
        header = headers[0][2]["header"]

    if lang in orca_langs:
        nplurals = nplurals_of(orca_header(orca_po(root, lang)))
    else:
        match = PLURAL_FORMS.match(header["Plural-Forms"]) if header else None
        nplurals = int(match.group(1)) if match else None

    seen: dict[tuple, tuple[int, str]] = {}
    entries: list[dict] = []
    for n, line, obj in parsed:
        if "header" in obj:
            continue
        reason = check_entry(obj, nplurals)
        if reason:
            errors.append(f"{rel}:{n}: {reason}")
            continue
        key = (obj.get("msgctxt"), obj["msgid"])
        if key in seen:
            first_n, first_line = seen[key]
            if first_line != line:
                errors.append(f"{rel}:{n}: same msgctxt and msgid as line {first_n}, different translation")
            continue
        seen[key] = (n, line)
        entries.append(obj)
    return errors, entries, header


def load_all(root: Path) -> tuple[list[str], dict[str, tuple[list[dict], dict | None]]]:
    trad = root / TRAD_DIR
    orca_langs = sorted(p.name for p in (root / I18N_DIR).iterdir() if orca_po(root, p.name).is_file()) \
        if (root / I18N_DIR).is_dir() else []
    errors: list[str] = []
    languages: dict[str, tuple[list[dict], dict | None]] = {}
    files = sorted(trad.glob("*.jsonl")) if trad.is_dir() else []
    lowered: dict[str, str] = {}
    for path in files:
        if path.stem.lower() in lowered:
            errors.append(f"{path.relative_to(root).as_posix()}: same language as {lowered[path.stem.lower()]} but for case")
            continue
        lowered[path.stem.lower()] = path.name
        file_errors, entries, header = load_language(root, path, orca_langs)
        errors += file_errors
        if entries:
            languages[path.stem] = (entries, header)
    return errors, languages


def po_string(value: str) -> str:
    for raw, escaped in (("\\", "\\\\"), ('"', '\\"'), ("\n", "\\n"), ("\t", "\\t"), ("\r", "\\r")):
        value = value.replace(raw, escaped)
    return f'"{value}"'


def po_entry(obj: dict) -> str:
    lines = [f"# {line}".rstrip() for line in obj.get("comment", "").split("\n")] if "comment" in obj else []
    if "flags" in obj:
        lines.append("#, " + ", ".join(obj["flags"]))
    for key in ("msgctxt", "msgid", "msgid_plural", "msgstr"):
        if key in obj:
            lines.append(f"{key} {po_string(obj[key])}")
    index = 0
    while f"msgstr[{index}]" in obj:
        lines.append(f"msgstr[{index}] {po_string(obj[f'msgstr[{index}]'])}")
        index += 1
    return "\n".join(lines) + "\n"


def new_header(header: dict) -> str:
    fields = [
        "Project-Id-Version: Orca Slicer",
        "PO-Revision-Date: ",
        "Last-Translator: ",
        "Language-Team: ",
        f"Language: {header['Language']}",
        "MIME-Version: 1.0",
        "Content-Type: text/plain; charset=UTF-8",
        "Content-Transfer-Encoding: 8bit",
        f"Plural-Forms: {header['Plural-Forms']}",
    ]
    return 'msgid ""\nmsgstr ""\n' + "".join(po_string(f + "\n") + "\n" for f in fields)


def find_tools() -> dict[str, str]:
    tools = {}
    for name in TOOLS:
        found = None
        if os.environ.get("COSMYX_GETTEXT_BIN"):
            found = shutil.which(name, path=os.environ["COSMYX_GETTEXT_BIN"])
        found = found or shutil.which(name)
        if not found:
            raise TradError(f"{name} not found (COSMYX_GETTEXT_BIN, then PATH): {INSTALL_HINT}")
        tools[name] = found
    return tools


def build_language(root: Path, lang: str, entries: list[dict], header: dict | None,
                   tools: dict[str, str], work: Path) -> bytes:
    orca = orca_po(root, lang)
    head = orca_header(orca) if header is None else new_header(header)
    cosmyx = work / "cosmyx.po"
    cosmyx.write_bytes((head + "".join("\n" + po_entry(e) for e in entries)).encode("utf-8"))
    merged = work / "merged.po"
    sources = [str(cosmyx)] + ([str(orca)] if header is None else [])
    for command in (
        [tools["msgcat"], "--use-first", "--no-wrap", "-o", str(merged)] + sources,
        [tools["msgfmt"], "-c", "--check-header", "-o", str(work / "tmp.mo"), str(merged)],
    ):
        done = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if done.returncode != 0:
            raise TradError(f"{lang}: {Path(command[0]).name} failed: {done.stderr.strip()}")
    return merged.read_bytes()


def run_check(root: Path) -> int:
    errors, languages = load_all(root)
    for error in errors:
        print(error, file=sys.stderr)
    if errors:
        return 1
    print(f"trad check: {sum(len(e) for e, _ in languages.values())} entries in {len(languages)} language(s)")
    return 0


def run_build(root: Path, out: Path) -> int:
    errors, languages = load_all(root)
    for error in errors:
        print(error, file=sys.stderr)
    if errors:
        return 1
    built: list[str] = []
    failed = False
    if languages:
        tools = find_tools()
        for lang in sorted(languages):
            entries, header = languages[lang]
            with tempfile.TemporaryDirectory() as tmp:
                try:
                    data = build_language(root, lang, entries, header, tools, Path(tmp))
                except TradError as exc:
                    print(exc, file=sys.stderr)
                    failed = True
                    continue
            target = out / lang / f"OrcaSlicer_{lang}.po"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            built.append(lang)
            print(f"trad build: {lang}, {len(entries)} entries -> {target}")
    out.mkdir(parents=True, exist_ok=True)
    (out / "trad.json").write_bytes((json.dumps({"languages": built}) + "\n").encode("utf-8"))
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", help="validate cosmyx-src/trad/*.jsonl (no gettext needed)")
    build = sub.add_parser("build", help="write the merged catalogues to DIR/<lang>/OrcaSlicer_<lang>.po")
    build.add_argument("--out", required=True, type=Path)
    for command in (check, build):
        command.add_argument("--root", type=Path, default=ROOT, help="repository root (default: this checkout)")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    try:
        return run_check(root) if args.command == "check" else run_build(root, args.out.resolve())
    except (TradError, OSError) as exc:
        print(f"trad {args.command}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
