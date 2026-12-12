"""File system utils"""

# -------------------------------------------------------------------------------------
# Search (on linux and macOS) using rg (ripgrep)
import subprocess
import json
import shutil
from typing import Callable, Any, Optional

# simple parser that returns list of dicts objects from a JSONL string
simple_jsonl_parser = lambda string: list(map(json.loads, string.splitlines()))

# --- Default Egress Function ---


def _ripgrep_json_parser(rg_output: str) -> list[dict]:
    """
    Parses the line-by-line JSON stream output from ripgrep (rg --json).

    This output is NOT a single valid JSON object, but a stream of JSON lines.
    We only care about 'match' entries for the results.
    """
    results = []

    # ripgrep outputs one JSON object per line, so we iterate line by line
    for line in rg_output.strip().split("\n"):
        if not line:
            continue

        try:
            data = json.loads(line)
        except json.JSONDecodeError:
            # Skip any lines that aren't valid JSON (shouldn't happen with --json)
            continue

        if data.get("type") == "match":
            match_data = data.get("data", {})

            # Extract key information from the match
            result = {
                "path": match_data.get("path", {}).get("text"),
                "line_number": match_data.get("line_number"),
                # The text of the matched line, decoded
                "line_text": match_data.get("lines", {}).get("text"),
                "submatches": [
                    {
                        "match_text": sub.get("match", {}).get("text"),
                        "start": sub.get("start"),
                        "end": sub.get("end"),
                    }
                    for sub in match_data.get("submatches", [])
                ],
            }
            results.append(result)

    return results


def search_folder_fast(
    search_term: str,
    path_to_search: str = ".",
    *,  # Enforce 'egress' as a keyword-only argument
    egress: Optional[Callable[[str], Any]] = _ripgrep_json_parser,
) -> Any:
    """
    Executes a fast, recursive search using ripgrep and processes the results.

    :param search_term: The regex pattern or text string to search for.
    :param path_to_search: The folder path to start searching from. Defaults to current directory.
    :param egress: A callable function to process the raw ripgrep output string.
                   Defaults to a parser that returns a list of dictionaries for matches.
                   If set to None, it defaults to a lambda returning the raw output (string).
                   You can also give it simple_jsonl_parser to get a list of all JSON objects in the output.
    :return: The output of the 'egress' function.

    Example usage:
    -------------
    >>> results = search_folder_fast("my_function_name", path_to_search='/path/to/project')  # doctest: +SKIP
    >>> for match in results:  # doctest: +SKIP
    ...     print(f"Found in {match['path']} at line {match['line_number']}: {match['line_text']}")  # doctest: +SKIP


    """

    if shutil.which("rg") is None:
        print("=" * 60)
        print(
            "🚨 Error: The 'rg' (ripgrep) command was not found in your system's PATH."
        )
        print("\nTo install ripgrep:")
        print("  - Linux (Debian/Ubuntu): sudo apt install ripgrep")
        print("  - macOS (Homebrew):      brew install ripgrep")
        print("  - Windows (Chocolatey):  choco install ripgrep")
        print(f"\nMore details: https://github.com/BurntSushi/ripgrep#installation")
        print("=" * 60)
        return None

    # Standard ripgrep command with JSON output
    # -i: case-insensitive, -r: recursive, -n: show line numbers
    # --json: outputs machine-readable JSON format
    # --color never: ensures no ANSI color codes in the output stream
    command = [
        "rg",
        "-i",
        "-r",
        "-n",
        "--json",
        "--color",
        "never",
        search_term,
        path_to_search,
    ]

    # Handle the default None case for egress (return raw string)
    if egress is None:
        egress = lambda x: x

    try:
        # Use text=True and capture_output=True for string output and capturing stdout/stderr
        result = subprocess.run(command, capture_output=True, text=True, check=True)

        # Call the egress function on the raw standard output
        return egress(result.stdout)

    except subprocess.CalledProcessError as e:
        # ripgrep returns a non-zero code if no matches are found.
        # This is expected behavior and should not be treated as an error
        # unless stderr indicates a true issue.
        # Check stderr for real errors
        if e.stderr:
            # Handle genuine errors like permissions or file issues
            print(f"A genuine ripgrep error occurred: {e.stderr.strip()}")
            return None

        # If check=True and return code is 1, it usually means "no matches found."
        # If there's no stderr, return the egress of an empty string (or handle as no results)
        return egress("")

    except FileNotFoundError:
        print(
            "Error: ripgrep ('rg') command not found. Please ensure it is installed and in your PATH."
        )
        return None


# Example usage will require 'rg' installed and a file system to search
# For demonstration purposes, assume 'rg' is installed and you are searching for 'wrap_kvs'
# search_results = search_folder_fast("wrap_kvs", path_to_search='/path/to/your/project')
#
# print(search_results)

# -------------------------------------------------------------------------------------
# General utils for file system operations

import os
from typing import Any
from collections.abc import Callable
from pathlib import Path
from functools import wraps, partial


# TODO: General pattern Consider generalizing to different conditions and actions
def enable_sourcing_from_file(func=None, *, write_output=False):
    """
    Decorator for functions enables the decorated function to source from a file.

    It is to be applied to functions that take a string or bytes as their first
    argument. Decorating the function will enable it to detect if the first argument
    is a file path, read the file content, call the function with the file content
    as the first argument. Optionally, the decorated function can write the result
    back to the file, or another file if specified.

    Args:
        write_output (bool or str): If True, write the output back to the file. If a
            string, write the output to the specified file path. Default is False.


    """
    if func is None:
        return partial(enable_sourcing_from_file, write_output=write_output)

    @wraps(func)
    def wrapper(*args, write_output=write_output, **kwargs):
        # Check if the first argument is a string and a valid file path
        if args and isinstance(args[0], str) and os.path.isfile(args[0]):
            file_path = args[0]
            # Read the file content
            with open(file_path) as file:
                file_content = file.read()
            # Call the function with the file content and other arguments
            new_args = (file_content,) + args[1:]
            result = func(*new_args, **kwargs)

            if write_output:
                if write_output is True:
                    write_output = file_path
                else:
                    assert isinstance(write_output, str), (
                        "write_output must be a string"
                    )
                # Write the result back to the file
                with open(write_output, "w") as file:
                    file.write(result)
            return result
        else:
            # If the first argument is not a file path, call the function as usual
            return func(*args, **kwargs)

    return wrapper


def do_nothing(*args, **kwargs) -> None:
    """Function that does nothing."""
    pass


def _app_data_rootdir():
    """
    Returns the full path of a directory suitable for storing application-specific data.

    On Windows, this is typically %APPDATA%.
    On macOS, this is typically ~/.config.
    On Linux, this is typically ~/.config.

    Returns:
        str: The full path of the app data folder.

    See https://github.com/i2mint/i2mint/issues/1.
    """
    if os.name == "nt":
        # Windows
        APP_DATA_ROOTDIR = os.getenv("APPDATA")
        if not APP_DATA_ROOTDIR:
            raise RuntimeError("APPDATA environment variable is not set")
    else:
        # macOS and Linux/Unix
        APP_DATA_ROOTDIR = os.path.expanduser("~/.config")

    if not os.path.isdir(APP_DATA_ROOTDIR):
        os.mkdir(APP_DATA_ROOTDIR)

    # Note: Joining to '' to be consistent with get_app_data_dir()
    return os.path.join(APP_DATA_ROOTDIR, "")


APP_DATA_ROOTDIR = _app_data_rootdir()


def get_app_data_dir(
    dirname="",
    *,
    if_exists: Callable[[str], Any] = do_nothing,
    if_does_not_exist: Callable[[str], Any] = os.mkdir,
    rootdir: str = APP_DATA_ROOTDIR,
):
    """
    Returns the full path of a directory suitable for storing application-specific data.

    It's a mini-framework for creating a directories: It allows us to specify what to do
    if the directory already exists, and what to do if it doesn't exist.

    Typical use case: We want to create a directory for storing application-specific
    data, but we don't want to write in a directory whose name is already taken if
    it's not "our" directory. To achieve this, we can specify ``if_exists`` to be a
    function that verifies, through some condition on the content (example, watermark
    or subdirectory structure), that the directory was indeed create by our
    application, and ``if_does_not_exist``to be a function that creates the directory
    and populates it with a watermark or otherwise recognizable content.

    :param dirname: The name of the directory to create.
    :param if_exists: A function to call if the directory already exists.
        By default, it does nothing. The main non-default use case is to validate the
        contents of the directory, and/or populate it.
        If you write a custome ``if_exists`` function, it is your responsibility to
        return the full path of the directory (unless your use case doesn't actually
        need that!)
    :param if_does_not_exist: A function to call if the directory does not exist.
        By default, it creates the directory with ``os.mkdir``. If you need to also
        create subdirectories, you can use ``os.makedirs``. You can also choose to
        raise an error, telling the user to create the directory manually.
    :param rootdir:
    :return:

    If you specify nothing else, you'll just get the system-dependent root directory for
    storing application-specific data:

    >>> app_data_dir = get_app_data_dir()
    >>> app_data_dir == APP_DATA_ROOTDIR
    True

    You can control what happens if the directory already exists, or if it doesn't.
    The callbacks take the full path of the directory as an argument, and usually return
    the path after doing something with it.

    >>> import os
    >>> def notify_user_that_path_does_not_exist(path):
    ...     print(f"The '{os.path.basename(path)}' subdirectory doesn't exist")
    ...     return path
    >>> dirpath = get_app_data_dir(
    ...     'nonexistent_dir',
    ...     if_does_not_exist=notify_user_that_path_does_not_exist
    ... )
    The 'nonexistent_dir' subdirectory doesn't exist

    For an example of how to use this function as a framework to make custom directory
    factories, see :func:`get_watermarked_dir`.

    """
    dirpath = os.path.join(rootdir, dirname)
    if os.path.isdir(dirpath):
        if if_exists is not None:
            if_exists(dirpath)
    else:
        if if_does_not_exist is not None:
            if_does_not_exist(dirpath)
    return dirpath


DFLT_WATERMARK = ".lkj"


def watermark_dir(dirpath: str, watermark: str = DFLT_WATERMARK):
    """Watermark."""
    (Path(dirpath) / watermark).touch()


def has_watermark(dirpath: str, watermark: str = DFLT_WATERMARK):
    """Check if a directory has a watermark."""
    return (Path(dirpath) / watermark).exists()


def _raise_watermark_error(dirpath, watermark):
    raise ValueError(
        f"Directory {dirpath} is not watermarked with {watermark}. "
        f"Perhaps you deleted the watermark file? If so, create the file and all will "
        f"be good. For example, you could do:\n"
        f"    import pathlib; (pathlib.Path('{dirpath}') / '{watermark}').touch()"
    )


def get_watermarked_dir(
    dirname: str,
    watermark: str = DFLT_WATERMARK,
    *,
    if_watermark_validation_fails: Callable[[str, str], Any] = _raise_watermark_error,
    make_dir: Callable[[str], Any] = os.mkdir,
    rootdir: str = APP_DATA_ROOTDIR,
):
    """Get a watermarked directory.

    >>> from functools import partial
    >>> import tempfile, os, shutil
    >>> testdir = os.path.join(tempfile.gettempdir(), 'watermark_testdir')
    >>> shutil.rmtree(testdir, ignore_errors=True)  # delete
    >>> os.makedirs(testdir, exist_ok=True)  # and recreate afresh
    >>> # Make a
    >>> f = partial(get_watermarked_dir, rootdir=testdir)
    >>> mytestdir = f('mytestdir', '.my_watermark')
    >>> os.listdir(testdir)
    ['mytestdir']
    >>> os.listdir(mytestdir)
    ['.my_watermark']
    >>> another_testdir = f('another_testdir')
    >>> os.listdir(another_testdir)
    ['.lkj']

    """

    def create_and_watermark(dirpath):
        make_dir(dirpath)
        watermark_dir(dirpath, watermark=watermark)

    def validate_watermark(dirpath):
        if not has_watermark(dirpath, watermark):
            return if_watermark_validation_fails(dirpath, watermark)

    return get_app_data_dir(
        dirname,
        if_exists=validate_watermark,
        if_does_not_exist=create_and_watermark,
        rootdir=rootdir,
    )


Filepath = str


def rename_file(
    file: Filepath,
    renamer_function: Callable[[str], str],
    *,
    dry_run: bool = True,
    verbose: bool = True,
):
    """
    This function takes a list of files and renames them using the provided renamer function.
    """
    if not isinstance(file, str):
        files = file
        for file in files:
            rename_file(file, renamer_function, dry_run=dry_run, verbose=verbose)

    new_name = renamer_function(file)
    if verbose:
        print(f"Renaming {file} to {new_name}")
    if not dry_run:
        os.rename(file, new_name)


def replace_in_file(
    path: Filepath,
    old: str,
    new: str,
    *,
    count: Optional[int] = 1,
    encoding: str = "utf-8",
    dry_run: bool = False,
) -> str:
    """Replace ``old`` by ``new`` in the text file at ``path``, only if ``old`` occurs exactly ``count``
    times (``count=None``: any number of times, at least once), and say what was done in one line.

    The guarded edit an agent otherwise writes by hand each time (read, check the count, replace, write
    back). Occurrences are counted as ``str.replace`` replaces them (left to right, never overlapping).
    The file is left untouched when the check fails, when the new text cannot be encoded, when ``dry_run``
    is true, or when ``old == new``. Otherwise it is written to a temporary file beside it, flushed to disk
    and renamed over it, keeping its line endings (``\\r\\n``, ``\\r``), its byte order mark (or its
    absence), its owner, group and permission bits, and its extended attributes (POSIX ACLs and labels,
    where the system lists them to the writer: Linux, and not ``trusted.*`` unless the writer is root;
    elsewhere a rename may drop them). A file that is not writable is
    refused, as an editor would. A symbolic link is followed: the file it points to is edited and the link
    stays. A hard link to the file keeps the old text, as with any rename-based write. The file is rewritten
    in place instead (so a hard link sees the new text) when a rename would lose something: its owner or
    group cannot be given to a new file, or its extended attributes cannot be copied; and when the folder
    refuses the temporary file, or the rename (a sticky folder such as ``/tmp`` holding another user's
    file). An in-place write is not atomic: if it fails, the old bytes are written back, and the system may
    clear a setgid bit, as for any write by someone outside the file's group.

    A ``ValueError`` names the file, the count expected and found, and the lines ``old`` starts on.

    >>> import os, tempfile
    >>> f = os.path.join(tempfile.mkdtemp(), "a.txt")
    >>> with open(f, "w") as fh:
    ...     _ = fh.write("x = 1\\ny = 1\\n")
    >>> replace_in_file(f, "x = 1", "x = 2")  # doctest: +ELLIPSIS
    '...a.txt: replaced 1 occurrence (line 1)'
    >>> replace_in_file(f, " = ", " := ")  # doctest: +ELLIPSIS
    Traceback (most recent call last):
    ...
    ValueError: ...a.txt: expected 1 occurrence of ' = ', found 2 (lines 1, 2)
    >>> replace_in_file(f, "= ", "== ", count=None)  # doctest: +ELLIPSIS
    '...a.txt: replaced 2 occurrences (lines 1, 2)'
    """
    if not isinstance(old, str) or not isinstance(new, str):
        raise TypeError("old and new must be strings")
    if not old:
        raise ValueError("old must be a non-empty string")
    if count is not None and (type(count) is not int or count < 1):
        raise ValueError(
            f"count must be a positive int, or None for 'at least once', not {count!r}"
        )
    with open(path, "rb") as fh:
        raw = fh.read()
    try:
        text = raw.decode(encoding)  # bytes, so \r\n and \r are kept as they are
    except UnicodeDecodeError as error:
        raise ValueError(f"{path}: not readable as {encoding}: {error}") from error
    found, lines = _occurrences(
        text, old
    )  # lines end with \n, \r\n or \r, never \f or \u2028
    if found == 0 or (count is not None and found != count):
        expected = (
            "at least one occurrence" if count is None else _plural(count, "occurrence")
        )
        hint = ""
        if not found and "\n" in old and "\r" not in old and "\r" in text:
            hint = " (the file's lines end with \\r: old's \\n does not match them)"
        raise ValueError(
            f"{path}: expected {expected} of {old!r}, found {found}"
            + (f" ({_where(lines)})" if found else "")
            + hint
        )
    if old == new:
        return f"{path}: unchanged, old == new ({_plural(found, 'occurrence')}, {_where(lines)})"
    try:  # before anything is written, so a text the encoding cannot hold never empties the file
        data = _encode_like(text.replace(old, new), raw, encoding)
    except UnicodeEncodeError as error:
        raise ValueError(
            f"{path}: the new text is not writable as {encoding}: {error}"
        ) from error
    if not dry_run:
        _write_bytes_atomically(path, data, original=raw)
    verb = "would replace" if dry_run else "replaced"
    return f"{path}: {verb} {_plural(found, 'occurrence')} ({_where(lines)})"


def _plural(n: int, noun: str) -> str:
    return f"{n} {noun}{'' if n == 1 else 's'}"


def _where(lines: list, *, shown: int = 10) -> str:
    """``'line 3'``, ``'lines 1, 4'``: the distinct line numbers, the first ``shown`` of them."""
    distinct = sorted(set(lines))
    listed = ", ".join(map(str, distinct[:shown])) + (
        ", ..." if len(distinct) > shown else ""
    )
    return f"line{'s' if len(distinct) > 1 else ''} {listed}"


def _occurrences(text: str, sub: str) -> tuple:
    """How many times ``sub`` occurs in ``text`` (as ``str.replace`` counts them), and the 1-based line
    each one starts on, lines ending with ``\\n``, ``\\r\\n`` or ``\\r``."""
    import re
    from bisect import bisect_right

    starts = [0] + [
        m.end() for m in re.finditer(r"\r\n|\r|\n", text)
    ]  # not splitlines: it also splits at \f
    found, lines, at = 0, [], text.find(sub)
    while at >= 0:
        found += 1
        lines.append(bisect_right(starts, at))
        at = text.find(sub, at + len(sub))
    return found, lines


def _encode_like(text: str, raw: bytes, encoding: str) -> bytes:
    """``text`` encoded as the file's ``raw`` bytes were: a utf-16 or utf-32 file keeps the byte order its
    mark names (or the one it was read in, with no mark), a ``utf-8-sig`` file without a mark gets none."""
    import codecs
    import sys

    name = codecs.lookup(encoding).name
    marks = {
        "utf-16": (
            (codecs.BOM_UTF16_LE, "utf-16-le"),
            (codecs.BOM_UTF16_BE, "utf-16-be"),
        ),
        "utf-32": (
            (codecs.BOM_UTF32_LE, "utf-32-le"),
            (codecs.BOM_UTF32_BE, "utf-32-be"),
        ),
    }
    if name in marks:
        for mark, codec in sorted(marks[name], key=lambda m: -len(m[0])):
            if raw.startswith(mark):
                return mark + text.encode(codec)
        return text.encode(
            f"{name}-{'le' if sys.byteorder == 'little' else 'be'}"
        )  # read with no mark
    if name == "utf-8-sig" and not raw.startswith(codecs.BOM_UTF8):
        return text.encode("utf-8")
    return text.encode(encoding)


def _write_bytes_atomically(path: Filepath, data: bytes, *, original: bytes) -> None:
    """Write ``data`` to the file ``path`` points to (through symbolic links): a temporary file beside it,
    flushed to disk, given the file's owner, group and permission bits, then renamed over it, and the
    folder flushed too. When a rename would lose the file's owner, group or extended attributes, or the
    folder refuses the temporary file or (sticky) the rename, the file is rewritten in place (``original``
    is written back if that fails)."""
    import errno
    import stat
    import tempfile

    target = os.path.realpath(path)
    effective = os.access in os.supports_effective_ids
    if not os.access(target, os.W_OK, effective_ids=effective):
        raise PermissionError(f"{path}: the file is not writable")
    st = os.stat(target)
    folder = os.path.dirname(target)
    try:
        fd, tmp = tempfile.mkstemp(dir=folder, prefix=".", suffix=".tmp")
    except (
        PermissionError
    ):  # the folder is not writable, the file is: no atomic write possible
        return _write_in_place(target, data, original)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        if hasattr(os, "chown"):
            try:
                os.chown(tmp, st.st_uid, st.st_gid)
            except OSError:  # not allowed to give it away
                pass
            kept = os.stat(tmp)
            if (kept.st_uid, kept.st_gid) != (
                st.st_uid,
                st.st_gid,
            ):  # the file would change hands
                os.unlink(tmp)
                return _write_in_place(target, data, original)
        if not _copy_extended_attributes(
            target, tmp
        ):  # an ACL or a label a new file would not carry
            os.unlink(tmp)
            return _write_in_place(target, data, original)
        os.chmod(
            tmp, stat.S_IMODE(st.st_mode)
        )  # after chown, which may clear setuid and setgid
        try:
            os.replace(tmp, target)
        except PermissionError as error:
            sticky = (
                os.name != "nt"
                and error.errno == errno.EPERM
                and os.stat(folder).st_mode & stat.S_ISVTX
            )
            if not sticky:  # e.g. a file another program holds open on Windows: never written behind its back
                raise
            os.unlink(
                tmp
            )  # only the owner may replace a file in a sticky folder; the writer may write it
            return _write_in_place(target, data, original)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    _fsync_folder(folder)


def _copy_extended_attributes(source: str, target: str) -> bool:
    """Give ``target`` exactly ``source``'s extended attributes (an inherited default ACL taken away), where
    the system lists them; whether it could."""
    if not hasattr(os, "listxattr"):
        return True
    try:
        names = os.listxattr(source)
        if any(
            n in ("security.ima", "security.evm") for n in names
        ):  # a hash of the old content: the kernel
            return False  # updates it on an in-place write, a copy would make the new file fail appraisal
        for name in names:
            os.setxattr(target, name, os.getxattr(source, name))
        for name in set(os.listxattr(target)) - set(names):
            os.removexattr(target, name)
        return all(os.getxattr(target, n) == os.getxattr(source, n) for n in names)
    except OSError as error:
        import errno

        unsupported = (errno.ENOTSUP, getattr(errno, "EOPNOTSUPP", errno.ENOTSUP))
        return error.errno in unsupported and not _listed(
            source
        )  # a file system without them, and none to keep


def _listed(path: str) -> list:
    try:
        return os.listxattr(path)
    except OSError:
        return []


def _write_in_place(target: str, data: bytes, original: bytes) -> None:
    """Rewrite the file itself, unbuffered; if that fails or is interrupted, write ``original`` back and raise
    (saying the file may be damaged when even that fails)."""
    fd = os.open(target, os.O_WRONLY | getattr(os, "O_BINARY", 0))
    try:
        try:
            _write_all(fd, data)
        except BaseException as error:
            try:
                _write_all(fd, original)
            except BaseException as again:
                raise OSError(
                    f"{target}: the write failed and the old text could not be put back: "
                    f"the file may be damaged ({again})"
                ) from error
            raise
    finally:
        os.close(fd)


def _write_all(fd: int, data: bytes) -> None:
    """``data`` as the whole content of the open file ``fd``, flushed to disk."""
    os.lseek(fd, 0, os.SEEK_SET)
    view = memoryview(data)
    while view:
        written = os.write(fd, view)
        if not written:  # a file system that stores nothing would loop for ever, the file half written
            raise OSError(5, "the write stored nothing")
        view = view[written:]
    os.ftruncate(fd, len(data))
    os.fsync(fd)


def _fsync_folder(folder: str) -> None:
    """Flush the folder's entry for a renamed file, where the system allows it (not on Windows)."""
    try:
        fd = os.open(folder, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)
