"""Find new bowdler releases on GitHub and install them over the
running copy, the way mkvauto and Ommata do.

A release carries bowdler-<version>.tar.gz (src/, scripts/,
pyproject.toml, uv.lock and rules/rules.example.yaml) and its .sha256.
The repository is private, so every request goes through the gh CLI,
which brings its own login. Installing downloads and checks both files,
extracts them, checks the source reports the expected version, then swaps
the files in. The running process keeps its loaded modules; the new
version starts at the next launch. Your rules file is never touched.

Only a copy installed by install.sh or run as an AppImage updates
itself. A git checkout updates with git. An AppImage downloads
Bowdler-<version>-x86_64.AppImage (and its .sha256) from the same
release and replaces the running file.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

REPO = "mmzim05/bowdler"

KIND_SELF = "self"
KIND_SOURCE = "source"
KIND_APPIMAGE = "appimage"

# What a release replaces. Anything else in the install (rules, venvs,
# transcripts) belongs to the user.
MANAGED = (
    "src",
    "scripts",
    "pyproject.toml",
    "uv.lock",
    "rules/rules.example.yaml",
)

# Changing either file means the environment may need a new sync.
DEPENDENCY_FILES = ("pyproject.toml", "uv.lock")

COMMAND_TIMEOUT = 600
VERSION_PATTERN = re.compile(r'^__version__ = "([^"]+)"$', re.MULTILINE)


class UpdateError(Exception):
    """An update step failed; the message is meant for the user."""


def asset_name(version: str) -> str:
    return f"bowdler-{version}.tar.gz"


def appimage_asset(version: str) -> str:
    return f"Bowdler-{version}-x86_64.AppImage"


def appimage_path() -> Path | None:
    """The AppImage file this process runs from, or None."""
    path = os.environ.get("APPIMAGE")
    return Path(path) if path else None


def kind(root: Path) -> str:
    """How the copy at root was installed."""
    if appimage_path() is not None:
        return KIND_APPIMAGE
    if (root / ".git").exists():
        return KIND_SOURCE
    return KIND_SELF


def parse(version: str) -> tuple[int, int, int] | None:
    """Split "X.Y.Z" into numbers, or return None."""
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", version)
    if match is None:
        return None
    return tuple(int(part) for part in match.groups())


def is_newer(version: str, than: str) -> bool:
    """Whether version is a later X.Y.Z than than."""
    first, second = parse(version), parse(than)
    if first is None or second is None:
        return False
    return first > second


def _gh(args: list[str], cwd: Path | None = None) -> str:
    """Run the gh CLI and return its output."""
    try:
        result = subprocess.run(
            ["gh", *args],
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=COMMAND_TIMEOUT,
            check=False,
        )
    except FileNotFoundError as error:
        raise UpdateError("The gh CLI is not installed.") from error
    except subprocess.TimeoutExpired as error:
        raise UpdateError("GitHub did not answer in time.") from error
    if result.returncode != 0:
        detail = result.stderr.strip() or "gh failed"
        raise UpdateError(f"GitHub request failed: {detail}")
    return result.stdout


def latest() -> str:
    """The newest release's version."""
    tag = _gh(
        ["api", f"repos/{REPO}/releases/latest", "--jq", ".tag_name"]
    ).strip()
    version = tag.removeprefix("v")
    if parse(version) is None:
        raise UpdateError("No release found.")
    return version


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _download(version: str, folder: Path, name: str | None = None) -> Path:
    """Download a release asset (the archive by default) and check it
    against its .sha256."""
    name = name or asset_name(version)
    _gh(
        [
            "release", "download", f"v{version}",
            "--repo", REPO,
            "--pattern", f"{name}*",
            "--dir", str(folder),
        ]
    )
    archive = folder / name
    checksum = folder / f"{name}.sha256"
    if not archive.exists() or not checksum.exists():
        raise UpdateError(f"Release v{version} has no {name}.")
    expected = checksum.read_text().split()[0]
    if _sha256(archive) != expected:
        raise UpdateError("The download does not match its checksum.")
    return archive


def _extract(archive: Path, destination: Path) -> None:
    """Unpack the archive, refusing paths that leave destination."""
    with tarfile.open(archive) as bundle:
        for member in bundle.getmembers():
            target = (destination / member.name).resolve()
            inside = target.is_relative_to(destination.resolve())
            if not inside or not (member.isfile() or member.isdir()):
                raise UpdateError(f"Unsafe path in archive: {member.name}")
        if hasattr(tarfile, "data_filter"):
            bundle.extractall(destination, filter="data")
        else:
            bundle.extractall(destination)


def _read_version(source: Path) -> str | None:
    init = source / "src" / "bowdler" / "__init__.py"
    if not init.exists():
        return None
    match = VERSION_PATTERN.search(init.read_text())
    return match.group(1) if match else None


def _swap_in(root: Path, new: Path, backup: Path) -> list[str]:
    """Move each managed file from new into root, old ones into backup.

    Returns the names it replaced. Any failure puts the old files back.
    """
    moved: list[str] = []
    try:
        for name in MANAGED:
            if not (new / name).exists():
                continue
            (backup / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            if (root / name).exists():
                shutil.move(root / name, backup / name)
            moved.append(name)
            shutil.move(new / name, root / name)
    except OSError as error:
        _restore(root, backup, moved)
        raise UpdateError(f"Could not install the update: {error}") from error
    return moved


def _restore(root: Path, backup: Path, names: list[str]) -> None:
    for name in names:
        if (root / name).is_dir():
            shutil.rmtree(root / name)
        elif (root / name).exists():
            (root / name).unlink()
        if (backup / name).exists():
            shutil.move(backup / name, root / name)


def _sync_environment(root: Path) -> None:
    uv = shutil.which("uv")
    if uv is None:
        raise UpdateError("uv is not installed, so dependencies cannot sync.")
    result = subprocess.run(
        [uv, "sync", "--frozen"],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=COMMAND_TIMEOUT,
        check=False,
    )
    if result.returncode != 0:
        raise UpdateError(f"uv sync failed: {result.stderr.strip()}")


def _dependency_state(root: Path) -> list[bytes | None]:
    return [
        (root / name).read_bytes() if (root / name).exists() else None
        for name in DEPENDENCY_FILES
    ]


def _install_appimage(version: str, target: Path) -> None:
    """Replace the AppImage at target with the one from release version."""
    with tempfile.TemporaryDirectory(prefix=".update-", dir=target.parent) as work:
        new = _download(version, Path(work), appimage_asset(version))
        new.chmod(0o755)
        try:
            os.replace(new, target)
        except OSError as error:
            raise UpdateError(f"Could not replace {target}: {error}") from error


def install(version: str, root: Path) -> None:
    """Download release version and swap it into root (or over the AppImage)."""
    if kind(root) == KIND_APPIMAGE:
        _install_appimage(version, appimage_path())
        return
    if kind(root) != KIND_SELF:
        raise UpdateError("This copy updates with git, not the updater.")
    with tempfile.TemporaryDirectory(prefix=".update-", dir=root) as work:
        work_dir = Path(work)
        archive = _download(version, work_dir)
        new = work_dir / "new"
        new.mkdir()
        _extract(archive, new)
        if _read_version(new) != version:
            raise UpdateError(f"The archive is not version {version}.")
        before = _dependency_state(root)
        backup = work_dir / "old"
        moved = _swap_in(root, new, backup)
        if _dependency_state(root) != before:
            try:
                _sync_environment(root)
            except UpdateError:
                _restore(root, backup, moved)
                raise
