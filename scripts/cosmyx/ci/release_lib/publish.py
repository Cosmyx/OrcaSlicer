"""Draft GitHub release of a Cosmyx release build (decision 0251).

The `publish` job of build.yml downloads the 7 deliverables of its own run
into one folder (one subfolder per artifact) and calls `release.py publish`:

- the assets are assembled: the macOS DMG, the Windows installers, each
  Windows portable folder zipped, the AppImages; exactly 1 DMG, 2 installers,
  2 portables and 2 AppImages, otherwise nothing is published (an empty
  portable folder counts as missing);
- the body is the notes committed at the tag, followed by the marker
  `<!-- cosmyx-profile-version: V -->` that `profiles.py` reads back as the
  latest recorded profile version;
- the draft is created on the existing tag (never a new tag), or an existing
  draft of that tag gets the new body and assets, and loses every asset that
  is not one of them, so it holds exactly the 7. A published release or a
  pre-release of that tag is refused.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence

from profiles import MARKER  # the line profiles.py reads back, defined once
from release_lib.plan import PRODUCT, ReleaseError, tag_display_version

# Expected count of each kind of asset in a release (3 OS, plan section 2).
EXPECTED = {"macOS DMG": 1, "Windows installer": 2, "Windows portable": 2, "Linux AppImage": 2}
PORTABLE_SUFFIX = "_portable"

Runner = Callable[[Sequence[str]], subprocess.CompletedProcess]


@dataclass(frozen=True)
class Asset:
    kind: str
    source: Path  # a file, or the portable folder to zip
    name: str  # file name in the release


def _in_portable(path: Path, root: Path) -> bool:
    return any(part.endswith(PORTABLE_SUFFIX) for part in path.relative_to(root).parts[:-1])


def find_assets(assets_dir: Path) -> list[Asset]:
    if not assets_dir.is_dir():
        raise ReleaseError(f"assets folder {assets_dir} does not exist: the publish job downloads the run's artifacts there")
    files = sorted(p for p in assets_dir.rglob("*") if p.is_file())
    found: list[Asset] = []
    for path in files:
        suffix = path.suffix.lower()
        if suffix == ".dmg":
            found.append(Asset("macOS DMG", path, path.name))
        elif suffix == ".exe" and not _in_portable(path, assets_dir):
            found.append(Asset("Windows installer", path, path.name))
        elif suffix == ".appimage":
            found.append(Asset("Linux AppImage", path, path.name))
    portables = sorted(p for p in assets_dir.rglob(f"*{PORTABLE_SUFFIX}") if p.is_dir())
    found += [Asset("Windows portable", folder, f"{folder.name}.zip") for folder in portables]
    return found


def check_assets(assets: Sequence[Asset]) -> None:
    counts = {kind: 0 for kind in EXPECTED}
    for asset in assets:
        counts[asset.kind] = counts.get(asset.kind, 0) + 1
    wrong = [f"{kind}: {counts.get(kind, 0)} (expected {count})" for kind, count in EXPECTED.items()
             if counts.get(kind, 0) != count]
    empty = sorted(asset.name for asset in assets
                   if asset.source.is_dir() and not any(p.is_file() for p in asset.source.rglob("*")))
    if empty:
        wrong.append(f"empty portable folder: {', '.join(empty)}")
    names = [asset.name for asset in assets]
    duplicates = sorted({name for name in names if names.count(name) > 1})
    if duplicates:
        wrong.append(f"same file name twice: {', '.join(duplicates)}")
    if wrong:
        detail = "; ".join(wrong)
        raise ReleaseError(
            f"the release needs the 7 deliverables of a build of every OS, found {len(assets)} ({detail}):"
            " build with os=all, then publish again")


def stage_assets(assets: Sequence[Asset], upload: Path) -> list[Path]:
    """Copy the files and zip the portable folders into `upload`."""
    upload.mkdir(parents=True, exist_ok=True)
    staged: list[Path] = []
    for asset in assets:
        target = upload / asset.name
        if asset.source.is_dir():
            shutil.make_archive(str(target.with_suffix("")), "zip", root_dir=asset.source)
        else:
            shutil.copy2(asset.source, target)
        staged.append(target)
    return staged


def release_body(notes: str, profile_version: str) -> str:
    return notes.rstrip("\n") + "\n\n" + MARKER.format(profile_version) + "\n"


def release_title(tag: str) -> str:
    return f"{PRODUCT} {tag_display_version(tag)}"


def _repo_args(repo: str) -> list[str]:
    return ["--repo", repo] if repo else []


def _api_repo(repo: str) -> str:
    return repo or "{owner}/{repo}"


def _failed(result: subprocess.CompletedProcess, what: str) -> ReleaseError:
    return ReleaseError(f"{what} failed: {(result.stderr or result.stdout or '').strip()}")


def publish(tag: str, repo: str, body_file: Path, files: Sequence[Path], run: Runner) -> str:
    """Create or update the draft release of `tag`; returns what was done."""
    ref = run(["api", f"repos/{_api_repo(repo)}/git/ref/tags/{tag}"])
    if ref.returncode != 0:
        raise ReleaseError(
            f"tag {tag} does not exist on GitHub: the release plan pushes it (it was a dry run, or the plan"
            " failed); start the release again")
    view = run(["release", "view", tag, *_repo_args(repo), "--json", "isDraft,isPrerelease,assets"])
    paths = [str(path) for path in files]
    if view.returncode == 0:
        state = json.loads(view.stdout or "{}")
        if not state.get("isDraft"):
            raise ReleaseError(f"release {tag} is already published: bump patch_version in the code to release again")
        if state.get("isPrerelease"):
            raise ReleaseError(f"release {tag} is a pre-release: the update check never offers it, untick it")
        edited = run(["release", "edit", tag, *_repo_args(repo), "--title", release_title(tag),
                      "--notes-file", str(body_file)])
        if edited.returncode != 0:
            raise _failed(edited, f"updating draft release {tag}")
        uploaded = run(["release", "upload", tag, *paths, *_repo_args(repo), "--clobber"])
        if uploaded.returncode != 0:
            raise _failed(uploaded, f"uploading the assets of {tag}")
        # An earlier publish of the same tag may hold files of another build that
        # --clobber does not replace (another name): remove them.
        keep = {Path(path).name for path in paths}
        stale = sorted({str(asset.get("name")) for asset in state.get("assets") or []
                        if isinstance(asset, dict) and asset.get("name") and asset.get("name") not in keep})
        for name in stale:
            deleted = run(["release", "delete-asset", tag, name, *_repo_args(repo), "--yes"])
            if deleted.returncode != 0:
                raise _failed(deleted, f"deleting the stale asset {name} of {tag}")
        return f"updated draft release {tag}"
    created = run(["release", "create", tag, *paths, *_repo_args(repo), "--draft", "--verify-tag",
                   "--title", release_title(tag), "--notes-file", str(body_file)])
    if created.returncode != 0:
        raise _failed(created, f"creating draft release {tag}")
    return f"created draft release {tag}"


def release_links(tag: str, repo: str, run: Runner) -> dict | None:
    """URL of the draft release of `tag` and each asset's browser download URL, or None when unreadable."""
    view = run(["release", "view", tag, *_repo_args(repo), "--json", "url,assets"])
    if view.returncode != 0:
        return None
    try:
        state = json.loads(view.stdout or "{}")
    except json.JSONDecodeError:
        return None
    if not isinstance(state, dict) or not isinstance(state.get("url"), str):
        return None
    assets = [{"name": str(asset.get("name")), "url": str(asset.get("url"))}
              for asset in state.get("assets") or [] if isinstance(asset, dict) and asset.get("name")]
    return {"url": state["url"], "assets": sorted(assets, key=lambda asset: asset["name"])}
