"""Tests of lkj.filesys.replace_in_file: the guarded one-call edit of a text file."""

import os
import stat

import pytest

from lkj.filesys import replace_in_file


def _file(tmp_path, text, name="f.txt"):
    path = tmp_path / name
    path.write_bytes(text.encode())
    return str(path)


def test_replaces_only_when_the_count_is_the_expected_one(tmp_path):
    f = _file(tmp_path, "a\nb\na\n")
    with pytest.raises(ValueError, match=r"expected 1 occurrence of 'a', found 2 \(lines 1, 3\)"):
        replace_in_file(f, "a", "z")
    assert open(f).read() == "a\nb\na\n"  # untouched
    assert replace_in_file(f, "a", "z", count=2).endswith("replaced 2 occurrences (lines 1, 3)")
    assert open(f).read() == "z\nb\nz\n"


def test_a_missing_string_names_the_file_and_changes_nothing(tmp_path):
    f = _file(tmp_path, "abc")
    for count in (1, None):
        with pytest.raises(ValueError, match="found 0$"):
            replace_in_file(f, "x", "y", count=count)
    with pytest.raises(ValueError, match="non-empty"):
        replace_in_file(f, "", "y")
    assert open(f).read() == "abc"


def test_line_endings_permissions_and_dry_run_are_kept(tmp_path):
    f = _file(tmp_path, "one\r\ntwo\r\n")
    os.chmod(f, 0o750)
    mode = stat.S_IMODE(os.stat(f).st_mode)  # what the system kept of it (Windows keeps only read-only)
    assert "would replace 1 occurrence (line 2)" in replace_in_file(f, "two", "2", dry_run=True)
    assert open(f, "rb").read() == b"one\r\ntwo\r\n"
    replace_in_file(f, "two", "2")
    assert open(f, "rb").read() == b"one\r\n2\r\n"
    assert stat.S_IMODE(os.stat(f).st_mode) == mode
    assert sorted(os.listdir(tmp_path)) == ["f.txt"]  # no temporary file left


def test_a_multiline_string_and_many_occurrences(tmp_path):
    f = _file(tmp_path, "x\n" * 12 + "def f():\n    pass\n")
    assert replace_in_file(f, "def f():\n    pass", "def f():\n    return 1").endswith("(line 13)")
    msg = replace_in_file(f, "x", "y", count=None)
    assert msg.endswith("(lines 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, ...)")
