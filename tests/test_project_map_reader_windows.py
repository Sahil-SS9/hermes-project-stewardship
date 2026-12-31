"""The reader on a platform without dir_fd/O_NOFOLLOW (Windows), checked on this machine.

What is pinned:
- the Windows path reads a plain file inside the project, within the bound;
- it refuses a link in any step, a reparse point, a special file, an oversized file, and a path that
  leaves the project or uses a backslash;
- the POSIX path stays fail-closed when directory handles are unavailable;
- the file opened must be the very file that was checked (a different inode is refused).
"""
from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from hermes_project_stewardship.projectmap import reader as reader_mod


def _place(tmp_path: Path) -> Path:
    place = tmp_path / "shop"
    (place / "src" / "shop").mkdir(parents=True)
    (place / "src" / "shop" / "service.py").write_bytes(b"alpha = 1\nbeta = 2\n")
    return place


def test_the_windows_path_reads_a_plain_project_file(tmp_path, monkeypatch):
    place = _place(tmp_path)
    monkeypatch.setattr(reader_mod, "_PLATFORM", "nt")
    assert reader_mod.open_within(place, "src/shop/service.py") == b"alpha = 1\nbeta = 2\n"


def test_the_windows_path_refuses_links_specials_and_escapes(tmp_path, monkeypatch):
    place = _place(tmp_path)
    outside = tmp_path / "outside.py"
    outside.write_text("secret = 1\n")
    os.symlink(place / "src" / "shop" / "service.py", place / "src" / "shop" / "link.py")
    os.symlink(tmp_path, place / "escape")
    pipe = place / "src" / "shop" / "pipe"
    if hasattr(os, "mkfifo"):
        os.mkfifo(pipe)
    else:
        pipe.mkdir()
    (place / "big.py").write_text("x" * (reader_mod.MAX_FILE_BYTES + 10))
    monkeypatch.setattr(reader_mod, "_PLATFORM", "nt")
    assert reader_mod.open_within(place, "src/shop/link.py") is None
    assert reader_mod.open_within(place, "escape/outside.py") is None
    assert reader_mod.open_within(place, "src/shop/pipe") is None
    assert reader_mod.open_within(place, "big.py") is None
    assert reader_mod.open_within(place, "../outside.py") is None
    assert reader_mod.open_within(place, "src\\shop\\service.py") is None
    assert reader_mod.open_within(place, "/etc/passwd") is None


def test_the_windows_path_refuses_a_reparse_point(tmp_path, monkeypatch):
    place = _place(tmp_path)
    real_lstat = os.lstat
    target = str(place / "src" / "shop" / "service.py")

    def lstat(path, *args, **kwargs):
        info = real_lstat(path, *args, **kwargs)
        if str(path) == target:
            fields = dict(info.__dict__) if hasattr(info, "__dict__") else {}
            return SimpleNamespace(st_mode=info.st_mode, st_size=info.st_size, st_dev=info.st_dev,
                                   st_ino=info.st_ino, st_mtime_ns=info.st_mtime_ns,
                                   st_file_attributes=reader_mod._FILE_ATTRIBUTE_REPARSE_POINT, **fields)
        return info

    monkeypatch.setattr(reader_mod.os, "lstat", lstat)
    monkeypatch.setattr(reader_mod, "_PLATFORM", "nt")
    assert reader_mod.open_within(place, "src/shop/service.py") is None


def test_the_windows_path_refuses_a_file_that_changed_between_check_and_open(tmp_path, monkeypatch):
    place = _place(tmp_path)
    real_lstat = os.lstat
    target = str(place / "src" / "shop" / "service.py")

    def lstat(path, *args, **kwargs):
        info = real_lstat(path, *args, **kwargs)
        if str(path) == target:
            return SimpleNamespace(st_mode=info.st_mode, st_size=info.st_size, st_dev=info.st_dev,
                                   st_ino=(info.st_ino or 1) + 12345, st_mtime_ns=info.st_mtime_ns,
                                   st_file_attributes=0)
        return info

    monkeypatch.setattr(reader_mod.os, "lstat", lstat)
    monkeypatch.setattr(reader_mod, "_PLATFORM", "nt")
    assert reader_mod.open_within(place, "src/shop/service.py") is None


def test_a_platform_without_directory_handles_is_still_refused(tmp_path, monkeypatch):
    place = _place(tmp_path)
    monkeypatch.setattr(reader_mod, "_HAS_DIR_FD", False)
    monkeypatch.setattr(reader_mod, "_PLATFORM", "posix")
    assert reader_mod.open_within(place, "src/shop/service.py") is None


@pytest.mark.skipif(os.name == "nt", reason="POSIX directory handles are not available on Windows")
def test_the_posix_path_is_unchanged(tmp_path, monkeypatch):
    place = _place(tmp_path)
    monkeypatch.setattr(reader_mod, "_PLATFORM", "posix")
    assert reader_mod.open_within(place, "src/shop/service.py") == b"alpha = 1\nbeta = 2\n"
