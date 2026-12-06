"""Tests for the in-app updater, with gh replaced by local files."""

import hashlib
import io
import tarfile
from pathlib import Path

import pytest

from bowdler import update


@pytest.fixture(autouse=True)
def not_appimage(monkeypatch):
    monkeypatch.delenv("APPIMAGE", raising=False)


def test_is_newer():
    assert update.is_newer("0.2.1", "0.2.0")
    assert update.is_newer("1.0.0", "0.9.9")
    assert not update.is_newer("0.2.0", "0.2.0")
    assert not update.is_newer("0.1.9", "0.2.0")
    assert not update.is_newer("nonsense", "0.2.0")


def test_kind_detects_git_checkout(tmp_path):
    assert update.kind(tmp_path) == update.KIND_SELF
    (tmp_path / ".git").mkdir()
    assert update.kind(tmp_path) == update.KIND_SOURCE


def make_release(folder: Path, version: str, files: dict[str, str]):
    """Write the archive and checksum a release would carry."""
    archive = folder / update.asset_name(version)
    with tarfile.open(archive, "w:gz") as bundle:
        for name, text in files.items():
            data = text.encode()
            info = tarfile.TarInfo(name)
            info.size = len(data)
            bundle.addfile(info, io.BytesIO(data))
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    (folder / f"{archive.name}.sha256").write_text(f"{digest}  {archive.name}\n")


def release_files(version: str, extra: dict[str, str] | None = None):
    files = {
        "src/bowdler/__init__.py": f'__version__ = "{version}"\n',
        "pyproject.toml": "[project]\n",
        "uv.lock": "lock\n",
    }
    files.update(extra or {})
    return files


@pytest.fixture
def installed(tmp_path):
    root = tmp_path / "app"
    (root / "src" / "bowdler").mkdir(parents=True)
    (root / "src" / "bowdler" / "__init__.py").write_text(
        '__version__ = "0.1.0"\n'
    )
    (root / "pyproject.toml").write_text("[project]\n")
    (root / "uv.lock").write_text("lock\n")
    (root / "rules").mkdir()
    (root / "rules" / "blasphemy-filter.yaml").write_text("mine\n")
    return root


@pytest.fixture
def fake_gh(tmp_path, monkeypatch):
    """Serve releases from a folder; return it."""
    releases = tmp_path / "releases"
    releases.mkdir()

    def run(args, cwd=None):
        if args[0] == "release":
            target = Path(args[args.index("--dir") + 1])
            for item in releases.iterdir():
                (target / item.name).write_bytes(item.read_bytes())
            return ""
        raise AssertionError(args)

    monkeypatch.setattr(update, "_gh", run)
    return releases


def test_install_swaps_files_and_keeps_rules(installed, fake_gh):
    make_release(
        fake_gh,
        "0.3.0",
        release_files("0.3.0", {"scripts/split.py": "print('hi')\n"}),
    )
    update.install("0.3.0", installed)
    init = installed / "src" / "bowdler" / "__init__.py"
    assert init.read_text() == '__version__ = "0.3.0"\n'
    assert (installed / "scripts" / "split.py").exists()
    assert (installed / "rules" / "blasphemy-filter.yaml").read_text() == (
        "mine\n"
    )
    assert not list(installed.glob(".update-*"))


def test_install_rejects_bad_checksum(installed, fake_gh):
    make_release(fake_gh, "0.3.0", release_files("0.3.0"))
    checksum = fake_gh / "bowdler-0.3.0.tar.gz.sha256"
    checksum.write_text("0" * 64 + "  bowdler-0.3.0.tar.gz\n")
    with pytest.raises(update.UpdateError, match="checksum"):
        update.install("0.3.0", installed)
    init = installed / "src" / "bowdler" / "__init__.py"
    assert init.read_text() == '__version__ = "0.1.0"\n'


def test_install_rejects_wrong_version(installed, fake_gh):
    make_release(fake_gh, "0.3.0", release_files("0.9.9"))
    with pytest.raises(update.UpdateError, match="not version"):
        update.install("0.3.0", installed)


def test_install_rejects_path_escape(installed, fake_gh):
    make_release(
        fake_gh, "0.3.0", release_files("0.3.0", {"../evil": "x\n"})
    )
    with pytest.raises(update.UpdateError, match="Unsafe"):
        update.install("0.3.0", installed)
    assert not (installed.parent / "evil").exists()


def test_install_refuses_git_checkout(installed, fake_gh):
    (installed / ".git").mkdir()
    with pytest.raises(update.UpdateError, match="git"):
        update.install("0.3.0", installed)


def test_failed_sync_restores_old_files(installed, fake_gh, monkeypatch):
    files = release_files("0.3.0", {"uv.lock": "new lock\n"})
    make_release(fake_gh, "0.3.0", files)

    def fail(root):
        raise update.UpdateError("uv sync failed")

    monkeypatch.setattr(update, "_sync_environment", fail)
    with pytest.raises(update.UpdateError, match="uv sync"):
        update.install("0.3.0", installed)
    assert (installed / "uv.lock").read_text() == "lock\n"
    init = installed / "src" / "bowdler" / "__init__.py"
    assert init.read_text() == '__version__ = "0.1.0"\n'


def test_latest_reads_tag(monkeypatch):
    monkeypatch.setattr(update, "_gh", lambda args, cwd=None: "v0.4.2\n")
    assert update.latest() == "0.4.2"
    monkeypatch.setattr(update, "_gh", lambda args, cwd=None: "oops\n")
    with pytest.raises(update.UpdateError):
        update.latest()


def make_appimage_release(folder: Path, version: str, body: bytes):
    image = folder / update.appimage_asset(version)
    image.write_bytes(body)
    digest = hashlib.sha256(body).hexdigest()
    (folder / f"{image.name}.sha256").write_text(f"{digest}  {image.name}\n")


@pytest.fixture
def appimage(tmp_path, monkeypatch):
    image = tmp_path / "apps" / "Bowdler.AppImage"
    image.parent.mkdir()
    image.write_bytes(b"old")
    monkeypatch.setenv("APPIMAGE", str(image))
    return image


def test_kind_detects_appimage(appimage, tmp_path):
    assert update.kind(tmp_path) == update.KIND_APPIMAGE


def test_install_replaces_appimage(appimage, fake_gh, tmp_path):
    make_appimage_release(fake_gh, "0.3.0", b"new")
    update.install("0.3.0", tmp_path)
    assert appimage.read_bytes() == b"new"
    assert appimage.stat().st_mode & 0o111
    assert not list(appimage.parent.glob(".update-*"))


def test_install_rejects_bad_appimage_checksum(appimage, fake_gh, tmp_path):
    make_appimage_release(fake_gh, "0.3.0", b"new")
    checksum = fake_gh / f"{update.appimage_asset('0.3.0')}.sha256"
    checksum.write_text("0" * 64 + "  x\n")
    with pytest.raises(update.UpdateError, match="checksum"):
        update.install("0.3.0", tmp_path)
    assert appimage.read_bytes() == b"old"
