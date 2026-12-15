"""Build step: put the Cosmyx translations into Orca's catalogues.

Listed in cosmyx_steps.py and run by ci.py from the repository root, with no
argument (``--root`` points it at another tree, for the tests). Pure Python,
standard library only: the gettext tools may be missing on a runner. The
Cosmyx translations are written at build time only and never committed in
localization/i18n/, so merging Orca never conflicts on a catalogue.

1. Every ``cosmyx-src/languages/addition/OrcaSlicer_<lang>.po`` (the
   languages Cosmyx adds, one flat file each, ``<lang>`` read from the file
   name) is copied to ``localization/i18n/<lang>/``. Anything else in that
   folder is an error. If Orca
   already ships that folder, the step fails: Orca now has the language, and
   someone has to decide which catalogue wins.
2. Every ``cosmyx-src/<feature>/I18N.json`` (features in name order) holds the
   translations that feature adds, and each entry is written into
   ``localization/i18n/<lang>/OrcaSlicer_<lang>.po``: an existing entry with
   the same (msgctxt, msgid) gets the new msgstr and loses its fuzzy flag;
   otherwise the entry is appended at the end of the catalogue.

I18N.json format (UTF-8): an object whose keys are Orca catalogue folder
names (``fr``, ``de``, ``zh_CN``, ``da_DK``...), each holding a list of
entries::

    {
      "fr": [
        {"msgid": "Cosmyx cloud", "msgstr": "Cloud Cosmyx"},
        {"msgctxt": "Navigation", "msgid": "Back", "msgstr": "Retour"},
        {"msgid": "%1% printer", "msgid_plural": "%1% printers",
         "msgstr": ["%1% imprimante", "%1% imprimantes"]}
      ]
    }

``msgctxt`` is optional. A plural entry has ``msgid_plural`` and a list of
exactly nplurals forms, nplurals being read from the catalogue's Plural-Forms
header. Strings are plain text (a real newline, not ``\\n``).

Errors (exit 1, nothing is written): a language folder that is neither in
localization/i18n nor in the addition, a malformed entry, a wrong number of
plural forms, a plural/singular mismatch with the catalogue, or one
(language, msgctxt, msgid) given two different msgstr, by two features or by
one. Each catalogue keeps its encoding and line endings, and entries the step
does not set are left byte for byte. Running it again on its own output
changes nothing.

Tests: ``python3 -m unittest discover -s cosmyx-src/languages -p 'test_*.py'``.
"""

import argparse
import json
import re
import sys
from pathlib import Path

ADDITION = Path("cosmyx-src") / "languages" / "addition"
ADDITION_NAME = re.compile(r"OrcaSlicer_([A-Za-z]{2,3}(?:_[A-Za-z0-9]+)*)\.po")
CATALOGUES = Path("localization") / "i18n"
ENTRY_KEYS = {"msgctxt", "msgid", "msgid_plural", "msgstr"}
KEYWORD = re.compile(r'^(msgctxt|msgid_plural|msgid|msgstr(?:\[\d+\])?)\s+(".*")\s*$')
ESCAPES = {"n": "\n", "t": "\t", "r": "\r", '"': '"', "\\": "\\", "a": "\a",
           "b": "\b", "f": "\f", "v": "\v"}


class StepError(Exception):
    """A problem that stops the step; nothing has been written."""


def catalogue_name(lang):
    return f"OrcaSlicer_{lang}.po"


def unquote(literal):
    """The text of a PO string literal ("..." with C escapes)."""
    body, out, i = literal[1:-1], [], 0
    while i < len(body):
        ch = body[i]
        if ch == "\\" and i + 1 < len(body):
            out.append(ESCAPES.get(body[i + 1], body[i + 1]))
            i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def quote(text):
    text = (text.replace("\\", "\\\\").replace('"', '\\"').replace("\t", "\\t")
            .replace("\r", "\\r").replace("\n", "\\n"))
    return f'"{text}"'


def render_field(keyword, text, eol):
    """One field, split after each embedded newline as gettext writes it."""
    parts = text.split("\n")
    pieces = [p + "\n" for p in parts[:-1]] + ([parts[-1]] if parts[-1] else [])
    if len(pieces) <= 1:
        return [f"{keyword} {quote(text)}{eol}"]
    return [f'{keyword} ""{eol}'] + [quote(p) + eol for p in pieces]


class Block:
    """One entry of a catalogue: its raw lines and the fields parsed from them."""

    def __init__(self, lines):
        self.lines = lines
        self.fields = {}
        self.msgstr_start = None
        self.obsolete = any(l.startswith("#~") for l in lines)
        current = None
        for index, line in enumerate(lines):
            text = line.rstrip("\r\n")
            match = KEYWORD.match(text)
            if match:
                current = match.group(1)
                self.fields[current] = unquote(match.group(2))
                if current.startswith("msgstr") and self.msgstr_start is None:
                    self.msgstr_start = index
            elif text.startswith('"') and current:
                self.fields[current] += unquote(text.strip())

    @property
    def is_entry(self):
        return not self.obsolete and "msgid" in self.fields and self.msgstr_start is not None

    def key(self):
        return (self.fields.get("msgctxt"), self.fields["msgid"])

    def msgstr(self):
        if "msgid_plural" in self.fields:
            forms, n = [], 0
            while f"msgstr[{n}]" in self.fields:
                forms.append(self.fields[f"msgstr[{n}]"])
                n += 1
            return forms
        return self.fields.get("msgstr", "")


class Catalogue:
    """A .po file as raw blocks, so untouched entries are written back as read."""

    def __init__(self, data, origin):
        self.origin = origin
        head = data[:4096].decode("ascii", "replace")
        charset = re.search(r"charset=([-\w]+)", head)
        self.encoding = charset.group(1) if charset else "utf-8"
        text = data.decode(self.encoding)
        self.eol = "\r\n" if "\r\n" in text else "\n"
        self.blocks, current = [], []
        for line in text.splitlines(keepends=True):
            if line.strip():
                current.append(line)
            else:
                if current:
                    self.blocks.append(Block(current))
                    current = []
                self.blocks.append(line)  # blank separator, kept as is
        if current:
            self.blocks.append(Block(current))
        self.index = {b.key(): b for b in self.blocks
                      if isinstance(b, Block) and b.is_entry and b.fields["msgid"]}
        header = next((b for b in self.blocks if isinstance(b, Block) and b.is_entry
                       and b.fields["msgid"] == ""), None)
        plural = re.search(r"nplurals\s*=\s*(\d+)", header.fields.get("msgstr", "")) if header else None
        self.nplurals = int(plural.group(1)) if plural else None

    def data(self):
        return "".join(b if isinstance(b, str) else "".join(b.lines)
                       for b in self.blocks).encode(self.encoding)

    def msgstr_lines(self, entry):
        if "msgid_plural" in entry:
            lines = []
            for n, form in enumerate(entry["msgstr"]):
                lines += render_field(f"msgstr[{n}]", form, self.eol)
            return lines
        return render_field("msgstr", entry["msgstr"], self.eol)

    def apply(self, entry):
        """Write one entry; return "set", "added" or None when already in place."""
        key = (entry.get("msgctxt"), entry["msgid"])
        block = self.index.get(key)
        if block is None:
            lines = []
            if "msgctxt" in entry:
                lines += render_field("msgctxt", entry["msgctxt"], self.eol)
            lines += render_field("msgid", entry["msgid"], self.eol)
            if "msgid_plural" in entry:
                lines += render_field("msgid_plural", entry["msgid_plural"], self.eol)
            lines += self.msgstr_lines(entry)
            last = self.blocks[-1] if self.blocks else ""
            if isinstance(last, Block):
                if not last.lines[-1].endswith(("\n", "\r")):
                    last.lines[-1] += self.eol
                self.blocks.append(self.eol)
            block = Block(lines)
            self.blocks.append(block)
            self.index[key] = block
            return "added"
        if ("msgid_plural" in entry) != ("msgid_plural" in block.fields):
            raise StepError(f"{self.origin}: {describe(key)} is "
                            f"{'plural' if 'msgid_plural' in block.fields else 'singular'} "
                            "in the catalogue but not in I18N.json")
        if "msgid_plural" in entry and entry["msgid_plural"] != block.fields["msgid_plural"]:
            raise StepError(f"{self.origin}: {describe(key)} has another msgid_plural in the catalogue")
        fuzzy = any(l.startswith("#,") and "fuzzy" in l for l in block.lines)
        if block.msgstr() == entry["msgstr"] and not fuzzy:
            return None
        head = []
        for line in block.lines[:block.msgstr_start]:
            if fuzzy and line.startswith("#|"):
                continue  # previous msgid of a fuzzy match, stale once cleared
            if fuzzy and line.startswith("#,"):
                flags = [f.strip() for f in line[2:].strip().split(",")]
                flags = [f for f in flags if f and f != "fuzzy"]
                if not flags:
                    continue
                line = "#, " + ", ".join(flags) + self.eol
            head.append(line)
        tail_eol = block.lines[-1].endswith(("\n", "\r"))
        lines = head + self.msgstr_lines(entry)
        if not tail_eol:
            lines[-1] = lines[-1].rstrip("\r\n")
        block.__init__(lines)
        self.index[key] = block
        return "set"


def describe(key):
    msgctxt, msgid = key
    return f"msgid {msgid!r}" + (f" (msgctxt {msgctxt!r})" if msgctxt is not None else "")


def check_entry(entry, where):
    if not isinstance(entry, dict):
        raise StepError(f"{where}: an entry must be an object")
    unknown = set(entry) - ENTRY_KEYS
    if unknown:
        raise StepError(f"{where}: unknown key(s) {', '.join(sorted(unknown))}")
    if not isinstance(entry.get("msgid"), str) or not entry["msgid"]:
        raise StepError(f"{where}: msgid must be a non-empty string")
    for key in ("msgctxt", "msgid_plural"):
        if key in entry and not isinstance(entry[key], str):
            raise StepError(f"{where}: {key} must be a string")
    msgstr = entry.get("msgstr")
    if "msgid_plural" in entry:
        if not isinstance(msgstr, list) or not all(isinstance(f, str) for f in msgstr):
            raise StepError(f"{where}: a plural entry needs msgstr as a list of strings")
    elif not isinstance(msgstr, str):
        raise StepError(f"{where}: msgstr must be a string")


def read_features(root):
    """{lang: {key: (feature, entry)}} from every I18N.json, features in name order."""
    wanted = {}
    for path in sorted((root / "cosmyx-src").glob("*/I18N.json"), key=lambda p: p.parent.name):
        feature = path.parent.name
        try:
            content = json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, UnicodeDecodeError) as error:
            raise StepError(f"{feature}/I18N.json: not valid UTF-8 JSON ({error})")
        if not isinstance(content, dict):
            raise StepError(f"{feature}/I18N.json: the top level must be an object of languages")
        for lang, entries in sorted(content.items()):
            if not isinstance(entries, list):
                raise StepError(f"{feature}/I18N.json: {lang} must hold a list of entries")
            for number, entry in enumerate(entries, 1):
                check_entry(entry, f"{feature}/I18N.json {lang} entry {number}")
                key = (entry.get("msgctxt"), entry["msgid"])
                seen = wanted.setdefault(lang, {}).get(key)
                if seen and (seen[1]["msgstr"] != entry["msgstr"]
                             or seen[1].get("msgid_plural") != entry.get("msgid_plural")):
                    raise StepError(f"{lang}: {describe(key)} is translated differently "
                                    f"by {seen[0]} and {feature}")
                wanted[lang][key] = (feature, entry)
    return wanted


def read_additions(root):
    """The added catalogues: {lang: path} of every addition/OrcaSlicer_<lang>.po."""
    folder = root / ADDITION
    if not folder.is_dir():
        return {}
    additions = {}
    for path in sorted(folder.iterdir()):
        match = ADDITION_NAME.fullmatch(path.name)
        if not match or not path.is_file():
            raise StepError(f"{ADDITION.as_posix()}/{path.name}: expected only files "
                            f"named OrcaSlicer_<lang>.po")
        additions[match.group(1)] = path
    return additions


def plan(root):
    """Compute every file to write: ({path: bytes}, copied, {lang: (set, added)})."""
    tree = root / CATALOGUES
    additions = read_additions(root)
    wanted = read_features(root)
    known = {p.name for p in tree.iterdir() if p.is_dir()} | set(additions)
    for lang in sorted(wanted):
        if lang not in known:
            raise StepError(f"I18N.json: unknown language folder {lang!r} "
                            f"(not in {CATALOGUES.as_posix()} nor in the addition)")
    outputs, counts, copied = {}, {}, 0
    for lang in sorted(known):
        is_addition = lang in additions
        source = additions[lang] if is_addition else tree / lang / catalogue_name(lang)
        target = tree / lang / catalogue_name(lang)
        if not is_addition and lang not in wanted:
            continue
        data = source.read_bytes()
        if lang in wanted:
            catalogue = Catalogue(data, f"{lang}/{catalogue_name(lang)}")
            done = {"set": 0, "added": 0}
            for key, (feature, entry) in wanted[lang].items():
                if "msgid_plural" in entry and len(entry["msgstr"]) != catalogue.nplurals:
                    raise StepError(f"{feature}/I18N.json {lang}: {describe(key)} has "
                                    f"{len(entry['msgstr'])} plural forms, the catalogue "
                                    f"has nplurals={catalogue.nplurals}")
                result = catalogue.apply(entry)
                if result:
                    done[result] += 1
            data = catalogue.data()
            counts[lang] = (done["set"], done["added"])
        if is_addition:
            if (tree / lang).exists():
                if not target.is_file() or target.read_bytes() != data:
                    raise StepError(f"{CATALOGUES.as_posix()}/{lang} already exists: Orca "
                                    f"now ships {lang}; drop or merge the Cosmyx catalogue "
                                    f"{ADDITION.as_posix()}/{catalogue_name(lang)}")
                if lang in counts:
                    counts[lang] = (0, 0)
                continue  # already applied by an earlier run
            copied += 1
        if not target.is_file() or target.read_bytes() != data:
            outputs[target] = data
    return outputs, copied, counts


def summary(copied, counts):
    parts = [f"{lang} {s} set/{a} added" for lang, (s, a) in sorted(counts.items())]
    return (f"apply_languages: {copied} catalogue(s) copied; entries: "
            + (", ".join(parts) if parts else "none"))


def main(argv=None, out=print):
    parser = argparse.ArgumentParser(description="Put the Cosmyx translations into Orca's catalogues.")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2],
                        help="repository root (default: this checkout)")
    args = parser.parse_args(argv)
    try:
        outputs, copied, counts = plan(args.root.resolve())
    except StepError as error:
        print(f"apply_languages: error: {error}", file=sys.stderr)
        return 1
    for path, data in outputs.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    out(summary(copied, counts))
    return 0


if __name__ == "__main__":
    sys.exit(main())
