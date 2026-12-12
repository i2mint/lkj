"""Tests for ``lkj.filesys`` (no real ripgrep or user data directory is touched)."""

import json
import os
import subprocess

import pytest

from lkj import filesys
from lkj.filesys import (
    _ripgrep_json_parser,
    do_nothing,
    enable_sourcing_from_file,
    get_app_data_dir,
    get_watermarked_dir,
    has_watermark,
    rename_file,
    search_folder_fast,
    simple_jsonl_parser,
    watermark_dir,
)


def _match_line(path="a.py", n=3, text="foo\n", sub="foo"):
    return json.dumps(
        {
            "type": "match",
            "data": {
                "path": {"text": path},
                "line_number": n,
                "lines": {"text": text},
                "submatches": [{"match": {"text": sub}, "start": 0, "end": 3}],
            },
        }
    )


def test_simple_jsonl_parser():
    assert simple_jsonl_parser('{"a": 1}\n{"b": 2}') == [{"a": 1}, {"b": 2}]


def test_ripgrep_json_parser_keeps_only_matches_and_skips_junk():
    out = "\n".join(
        [json.dumps({"type": "begin"}), "not json", "", _match_line(), '{"type":"end"}']
    )
    assert _ripgrep_json_parser(out) == [
        {
            "path": "a.py",
            "line_number": 3,
            "line_text": "foo\n",
            "submatches": [{"match_text": "foo", "start": 0, "end": 3}],
        }
    ]


class _Done:
    def __init__(self, stdout=""):
        self.stdout = stdout


def test_search_folder_fast_without_rg_returns_none(monkeypatch, capsys):
    monkeypatch.setattr(filesys.shutil, "which", lambda name: None)
    assert search_folder_fast("x") is None
    assert "ripgrep" in capsys.readouterr().out


def test_search_folder_fast_parses_output_and_raw_egress(monkeypatch):
    monkeypatch.setattr(filesys.shutil, "which", lambda name: "/usr/bin/rg")
    calls = []

    def fake_run(cmd, **kw):
        calls.append(cmd)
        return _Done(_match_line())

    monkeypatch.setattr(filesys.subprocess, "run", fake_run)
    (hit,) = search_folder_fast("foo", "some/dir")
    assert hit["path"] == "a.py"
    assert calls[0][-2:] == ["foo", "some/dir"]
    assert search_folder_fast("foo", egress=None) == _match_line()


def test_search_folder_fast_no_match_and_real_error(monkeypatch, capsys):
    monkeypatch.setattr(filesys.shutil, "which", lambda name: "/usr/bin/rg")

    def no_match(cmd, **kw):
        raise subprocess.CalledProcessError(1, cmd, stderr="")

    monkeypatch.setattr(filesys.subprocess, "run", no_match)
    assert search_folder_fast("foo") == []

    def bad(cmd, **kw):
        raise subprocess.CalledProcessError(2, cmd, stderr="boom")

    monkeypatch.setattr(filesys.subprocess, "run", bad)
    assert search_folder_fast("foo") is None
    assert "boom" in capsys.readouterr().out

    def missing(cmd, **kw):
        raise FileNotFoundError

    monkeypatch.setattr(filesys.subprocess, "run", missing)
    assert search_folder_fast("foo") is None


def test_enable_sourcing_from_file(tmp_path):
    @enable_sourcing_from_file
    def shout(s):
        return s.upper()

    f = tmp_path / "in.txt"
    f.write_text("abc")
    assert shout("abc") == "ABC"  # not a path: used as is
    assert shout(str(f)) == "ABC"  # a path: content is read
    assert f.read_text() == "abc"

    out = tmp_path / "out.txt"
    assert shout(str(f), write_output=str(out)) == "ABC"
    assert out.read_text() == "ABC"
    assert shout(str(f), write_output=True) == "ABC"
    assert f.read_text() == "ABC"


def test_enable_sourcing_from_file_factory_form(tmp_path):
    @enable_sourcing_from_file(write_output=True)
    def shout(s):
        return s.upper()

    f = tmp_path / "in.txt"
    f.write_text("abc")
    shout(str(f))
    assert f.read_text() == "ABC"


def test_do_nothing():
    assert do_nothing(1, a=2) is None


def test_get_app_data_dir_callbacks(tmp_path):
    root = str(tmp_path) + os.sep
    made = get_app_data_dir("new", rootdir=root)
    assert os.path.isdir(made)
    seen = []
    again = get_app_data_dir("new", rootdir=root, if_exists=seen.append)
    assert again == made and seen == [made]
    # None callbacks are allowed
    assert get_app_data_dir("other", rootdir=root, if_does_not_exist=None)
    assert not os.path.isdir(os.path.join(root, "other"))


def test_watermark_roundtrip_and_validation_failure(tmp_path):
    d = tmp_path / "d"
    d.mkdir()
    assert not has_watermark(str(d))
    watermark_dir(str(d))
    assert has_watermark(str(d))

    root = str(tmp_path) + os.sep
    p = get_watermarked_dir("wm", rootdir=root)
    assert has_watermark(p)
    assert get_watermarked_dir("wm", rootdir=root) == p  # second call validates
    os.remove(os.path.join(p, ".lkj"))
    with pytest.raises(ValueError, match="not watermarked"):
        get_watermarked_dir("wm", rootdir=root)


def test_rename_file_dry_run_and_real(tmp_path, capsys):
    f = tmp_path / "a.txt"
    f.write_text("x")
    rename_file(str(f), lambda p: p + ".bak")  # dry run by default
    assert f.exists()
    assert "Renaming" in capsys.readouterr().out
    rename_file(str(f), lambda p: p + ".bak", dry_run=False, verbose=False)
    assert not f.exists() and (tmp_path / "a.txt.bak").exists()


# replace_in_file: the guarded one-call edit of a text file

import stat  # noqa: E402

from lkj.filesys import replace_in_file  # noqa: E402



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


def test_count_must_be_a_positive_int_or_none(tmp_path):
    f = _file(tmp_path, "a")
    for count in (0, -1, True, 2.0):
        with pytest.raises(ValueError, match="count must be"):
            replace_in_file(f, "a", "b", count=count)
    with pytest.raises(TypeError):
        replace_in_file(f, b"a", "b")
    with pytest.raises(ValueError, match="expected at least one occurrence of 'z', found 0"):
        replace_in_file(f, "z", "y", count=None)
    with pytest.raises(ValueError, match="expected 2 occurrences of 'a', found 1"):
        replace_in_file(f, "a", "y", count=2)


def test_occurrences_are_counted_as_str_replace_does(tmp_path):
    f = _file(tmp_path, "aaa\n")
    assert replace_in_file(f, "aa", "b") == f"{f}: replaced 1 occurrence (line 1)"
    assert open(f).read() == "ba\n"


def test_lines_are_numbered_whatever_their_ending_and_listed_once(tmp_path):
    f = _file(tmp_path, "a\rb\rX X\r\r\nX\n")
    assert replace_in_file(f, "X", "Y", count=3).endswith("(lines 3, 5)")
    assert open(f, "rb").read() == b"a\rb\rY Y\r\r\nY\n"


def test_a_crlf_file_says_why_a_newline_does_not_match(tmp_path):
    f = _file(tmp_path, "a\r\nb\r\n")
    with pytest.raises(ValueError, match="end with"):
        replace_in_file(f, "a\nb", "c")


def test_a_file_not_in_the_encoding_is_named(tmp_path):
    path = tmp_path / "f.bin"
    path.write_bytes(b"\xff\xfe\xfa")
    with pytest.raises(ValueError, match="f.bin: not readable as utf-8"):
        replace_in_file(str(path), "a", "b")


def test_nothing_is_written_when_old_is_new(tmp_path):
    f = _file(tmp_path, "abc")
    os.utime(f, (1, 1))
    replace_in_file(f, "b", "b")
    assert os.stat(f).st_mtime == 1


@pytest.mark.skipif(not hasattr(os, "symlink") or os.name == "nt", reason="symbolic links")
def test_a_symbolic_link_is_followed_and_kept(tmp_path):
    target = _file(tmp_path, "hello", name="target.txt")
    link = tmp_path / "link.txt"
    link.symlink_to(target)
    replace_in_file(str(link), "hello", "bye")
    assert link.is_symlink() and open(target).read() == "bye"


@pytest.mark.skipif(os.name == "nt" or not hasattr(os, "geteuid") or os.geteuid() != 0, reason="needs root")
def test_the_owner_and_special_bits_are_kept(tmp_path):
    f = _file(tmp_path, "abc")
    os.chown(f, 65534, 65534)
    os.chmod(f, 0o2750)
    replace_in_file(f, "b", "x")
    st = os.stat(f)
    assert (st.st_uid, st.st_gid, stat.S_IMODE(st.st_mode)) == (65534, 65534, 0o2750)


def test_a_failed_write_leaves_the_file_and_no_temporary_file(tmp_path, monkeypatch):
    f = _file(tmp_path, "abc")

    def refuse(src, dst):
        raise OSError("refused")

    monkeypatch.setattr(os, "replace", refuse)
    with pytest.raises(OSError, match="refused"):
        replace_in_file(f, "b", "x")
    assert open(f).read() == "abc" and sorted(os.listdir(tmp_path)) == ["f.txt"]


def test_the_temporary_file_is_made_beside_the_file(tmp_path, monkeypatch):
    import tempfile

    f = _file(tmp_path, "abc")
    seen = []
    real = tempfile.mkstemp
    monkeypatch.setattr(tempfile, "mkstemp", lambda **kw: seen.append(kw["dir"]) or real(**kw))
    replace_in_file(f, "b", "x")
    assert seen == [str(tmp_path)]


def test_a_folder_that_cannot_take_a_temporary_file_is_written_in_place(tmp_path, monkeypatch):
    import tempfile

    f = _file(tmp_path, "a\r\nb")

    def refuse(**kw):
        raise PermissionError("folder")

    monkeypatch.setattr(tempfile, "mkstemp", refuse)
    replace_in_file(f, "b", "x")
    assert open(f, "rb").read() == b"a\r\nx"


@pytest.mark.parametrize("in_place", [False, True])
def test_a_text_the_encoding_cannot_hold_leaves_the_file_whole(tmp_path, monkeypatch, in_place):
    import tempfile

    path = tmp_path / "f.txt"
    path.write_bytes("café old".encode("latin-1"))
    if in_place:
        monkeypatch.setattr(tempfile, "mkstemp", lambda **kw: (_ for _ in ()).throw(PermissionError("folder")))
    for dry_run in (True, False):
        with pytest.raises(ValueError, match="f.txt: the new text is not writable as latin-1"):
            replace_in_file(str(path), "old", "€", encoding="latin-1", dry_run=dry_run)
    assert path.read_bytes() == "café old".encode("latin-1")
    assert replace_in_file(str(path), "old", "new", encoding="latin-1").endswith("replaced 1 occurrence (line 1)")
    assert path.read_bytes() == "café new".encode("latin-1")


def test_a_form_feed_or_a_line_separator_does_not_end_a_line(tmp_path):
    for text, line in (("a = 1\n\x0c\nb = 1\nTARGET\n", 4), ("x y\nTARGET\n", 2), ("x\x0by\x1cz\x85\nTARGET\n", 2)):
        f = _file(tmp_path, text)
        assert replace_in_file(f, "TARGET", "T", dry_run=True).endswith(f"(line {line})")


def test_old_equal_to_new_says_nothing_changed(tmp_path):
    f = _file(tmp_path, "abc")
    assert replace_in_file(f, "b", "b") == f"{f}: unchanged, old == new (1 occurrence, line 1)"


@pytest.mark.skipif(os.name == "nt" or not hasattr(os, "geteuid") or os.geteuid() == 0, reason="root writes anything")
def test_a_file_that_is_not_writable_is_refused(tmp_path):
    f = _file(tmp_path, "abc")
    os.chmod(f, 0o444)
    with pytest.raises(PermissionError, match="not writable"):
        replace_in_file(f, "b", "x")
    assert open(f).read() == "abc"


@pytest.mark.skipif(os.name == "nt", reason="sticky folders are POSIX")
def test_a_sticky_folder_that_refuses_the_rename_is_written_in_place(tmp_path, monkeypatch):
    import errno

    folder = tmp_path / "sticky"
    folder.mkdir()
    os.chmod(folder, 0o1777)
    f = _file(folder, "abcdef")
    inode = os.stat(f).st_ino

    def refuse(src, dst):
        raise PermissionError(errno.EPERM, "not the owner")

    monkeypatch.setattr(os, "replace", refuse)
    replace_in_file(f, "bcdef", "x")  # shorter: the old tail must not stay
    assert open(f).read() == "ax" and os.stat(f).st_ino == inode and sorted(os.listdir(folder)) == ["f.txt"]


def test_any_other_refused_rename_raises_and_leaves_the_file(tmp_path, monkeypatch):
    import errno

    f = _file(tmp_path, "abc")

    def refuse(src, dst):
        raise PermissionError(errno.EACCES, "held open by another program")

    monkeypatch.setattr(os, "replace", refuse)
    with pytest.raises(PermissionError):
        replace_in_file(f, "b", "x")
    assert open(f).read() == "abc" and sorted(os.listdir(tmp_path)) == ["f.txt"]


@pytest.mark.skipif(os.name == "nt" or not hasattr(os, "geteuid") or os.geteuid() != 0, reason="needs root")
def test_a_file_whose_owner_cannot_be_kept_is_written_in_place(tmp_path, monkeypatch):
    f = _file(tmp_path, "abcdef")
    os.chown(f, 65534, 65534)
    os.chmod(f, 0o6750)
    inode = os.stat(f).st_ino

    def refuse(*args):
        raise PermissionError("not yours to give")

    monkeypatch.setattr(os, "chown", refuse)
    replace_in_file(f, "bcdef", "x")
    st = os.stat(f)
    assert (st.st_ino, st.st_uid, st.st_gid, stat.S_IMODE(st.st_mode)) == (inode, 65534, 65534, 0o6750)
    assert open(f).read() == "ax" and sorted(os.listdir(tmp_path)) == ["f.txt"]


def test_extended_attributes_are_kept(tmp_path):
    f = _file(tmp_path, "abcdef")
    try:
        os.setxattr(f, "user.origin", b"kept")
    except (AttributeError, OSError):
        pytest.skip("no user extended attributes here")
    replace_in_file(f, "bcdef", "x")
    assert open(f).read() == "ax" and os.getxattr(f, "user.origin") == b"kept"
    assert sorted(os.listdir(tmp_path)) == ["f.txt"]


def test_attributes_that_cannot_be_copied_mean_an_in_place_write(tmp_path, monkeypatch):
    f = _file(tmp_path, "abcdef")
    try:
        os.setxattr(f, "user.origin", b"kept")
    except (AttributeError, OSError):
        pytest.skip("no user extended attributes here")
    inode = os.stat(f).st_ino

    def refuse(*args):
        raise PermissionError("no")

    monkeypatch.setattr(os, "setxattr", refuse)
    replace_in_file(f, "bcdef", "x")
    assert open(f).read() == "ax" and os.stat(f).st_ino == inode and os.getxattr(f, "user.origin") == b"kept"
    assert sorted(os.listdir(tmp_path)) == ["f.txt"]


@pytest.mark.parametrize("new", ["xyz", "y" * 20000])
@pytest.mark.parametrize("error", [OSError(27, "File too large"), KeyboardInterrupt()])
def test_a_failed_in_place_write_puts_the_old_bytes_back(tmp_path, monkeypatch, new, error):
    import tempfile

    f = _file(tmp_path, "abcdef" * 100)
    monkeypatch.setattr(tempfile, "mkstemp", lambda **kw: (_ for _ in ()).throw(PermissionError("folder")))
    real, calls = os.write, []

    def half_then_fail(fd, data):
        calls.append(len(data))
        if len(calls) == 1:
            return real(fd, bytes(data[: max(1, len(data) // 2)]))  # a part of the new text reaches the file
        if len(calls) == 2:
            raise error
        return real(fd, data)

    monkeypatch.setattr(os, "write", half_then_fail)
    with pytest.raises(type(error)):
        replace_in_file(f, "abcdef" * 100, new)
    assert open(f).read() == "abcdef" * 100


def test_inherited_attributes_are_taken_off_the_new_file(tmp_path, monkeypatch):
    import tempfile

    f = _file(tmp_path, "abc")
    try:
        os.setxattr(f, "user.probe", b"x")
        os.removexattr(f, "user.probe")
    except (AttributeError, OSError):
        pytest.skip("no user extended attributes here")
    real = tempfile.mkstemp

    def inheriting(**kw):
        fd, tmp = real(**kw)
        os.setxattr(tmp, "user.inherited", b"x")
        return fd, tmp

    monkeypatch.setattr(tempfile, "mkstemp", inheriting)
    replace_in_file(f, "b", "x")
    assert open(f).read() == "axc" and os.listxattr(f) == [] and sorted(os.listdir(tmp_path)) == ["f.txt"]


@pytest.mark.skipif(os.name == "nt" or not hasattr(os, "geteuid") or os.geteuid() != 0, reason="needs root")
def test_a_group_that_cannot_be_kept_means_an_in_place_write(tmp_path, monkeypatch):
    f = _file(tmp_path, "abcdef")
    os.chown(f, 65534, 65534)
    inode, real = os.stat(f).st_ino, os.chown
    monkeypatch.setattr(os, "chown", lambda path, uid, gid: real(path, uid, 0))  # the owner kept, not the group
    replace_in_file(f, "bcdef", "x")
    st = os.stat(f)
    assert (st.st_ino, st.st_uid, st.st_gid) == (inode, 65534, 65534) and open(f).read() == "ax"


def test_a_utf16_file_without_a_mark_stays_without_one(tmp_path):
    import sys

    codec = "utf-16-le" if sys.byteorder == "little" else "utf-16-be"
    path = tmp_path / "f.txt"
    path.write_bytes("old text".encode(codec))
    replace_in_file(str(path), "old", "new", encoding="UTF16")
    assert path.read_bytes() == "new text".encode(codec)


@pytest.mark.parametrize(
    "encoding, mark, codec",
    [
        ("utf-16", b"\xfe\xff", "utf-16-be"),
        ("utf-16", b"\xff\xfe", "utf-16-le"),
        ("utf-32", b"\x00\x00\xfe\xff", "utf-32-be"),
        ("utf-8-sig", b"", "utf-8"),
        ("utf-8-sig", b"\xef\xbb\xbf", "utf-8"),
        ("utf-8", b"\xef\xbb\xbf", "utf-8"),
    ],
)
def test_the_byte_order_mark_and_its_byte_order_are_kept(tmp_path, encoding, mark, codec):
    path = tmp_path / "f.txt"
    path.write_bytes(mark + "old text\r\n".encode(codec))
    replace_in_file(str(path), "old", "new", encoding=encoding)
    assert path.read_bytes() == mark + "new text\r\n".encode(codec)


def test_a_write_that_stores_nothing_is_a_failure(tmp_path, monkeypatch):
    import tempfile

    f = _file(tmp_path, "abcdef")
    monkeypatch.setattr(tempfile, "mkstemp", lambda **kw: (_ for _ in ()).throw(PermissionError("folder")))
    real, calls = os.write, []
    monkeypatch.setattr(os, "write", lambda fd, data: calls.append(1) or (0 if len(calls) == 1 else real(fd, data)))
    with pytest.raises(OSError, match="stored nothing"):
        replace_in_file(f, "bcdef", "x")
    assert open(f).read() == "abcdef"


def test_a_restore_that_fails_too_says_the_file_may_be_damaged(tmp_path, monkeypatch):
    import tempfile

    f = _file(tmp_path, "abcdef")
    monkeypatch.setattr(tempfile, "mkstemp", lambda **kw: (_ for _ in ()).throw(PermissionError("folder")))

    def full(fd, data):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(os, "write", full)
    with pytest.raises(OSError, match="may be damaged"):
        replace_in_file(f, "bcdef", "x")


@pytest.mark.skipif(not __import__("sys").platform.startswith("linux"), reason="RLIMIT_FSIZE and SIGXFSZ as on Linux")
@pytest.mark.parametrize("size, longer", [(100, 2000), (4000, 2000), (20000, 9000)])  # under and over a buffer
def test_an_in_place_write_cut_short_by_the_system_is_undone(tmp_path, monkeypatch, size, longer):
    import resource
    import signal
    import tempfile

    f = _file(tmp_path, "a" * size)
    monkeypatch.setattr(tempfile, "mkstemp", lambda **kw: (_ for _ in ()).throw(PermissionError("folder")))
    limits = resource.getrlimit(resource.RLIMIT_FSIZE)
    handler = signal.signal(signal.SIGXFSZ, signal.SIG_IGN)  # a write past the limit fails, the process lives
    resource.setrlimit(resource.RLIMIT_FSIZE, (size + 100, limits[1]))
    try:
        with pytest.raises(OSError):
            replace_in_file(f, "a" * size, "b" * (size + longer))  # longer than the limit allows
    finally:
        resource.setrlimit(resource.RLIMIT_FSIZE, limits)
        signal.signal(signal.SIGXFSZ, handler)
    assert open(f).read() == "a" * size
