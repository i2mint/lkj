"""Tests for ``lkj.importing``: ``import_object`` and namespace forwarding."""

import importlib
import sys

import pytest

from lkj.importing import (
    NamespaceForwardingFinder,
    NamespaceForwardingLoader,
    import_object,
    register_namespace_forwarding,
)


def test_import_object_errors():
    assert import_object("os.path.join").__name__ == "join"
    with pytest.raises(ImportError, match="does not contain a module path"):
        import_object("nodots")
    with pytest.raises(ImportError, match="is not found in"):
        import_object("os.path.no_such_thing")


def test_finder_only_claims_source_namespace():
    finder = NamespaceForwardingFinder("fwd_src", "json")
    assert finder.find_spec("something_else", None) is None
    spec = finder.find_spec("fwd_src.decoder", None)
    assert spec is not None and spec.name == "fwd_src.decoder"


def test_loader_forwards_to_target_module():
    loader = NamespaceForwardingLoader("fwd_src.decoder", "fwd_src", "json")
    try:
        module = loader.load_module("fwd_src.decoder")
        import json.decoder

        assert module is json.decoder  # already loaded target is returned as is
    finally:
        sys.modules.pop("fwd_src.decoder", None)


def test_loader_missing_target_raises():
    loader = NamespaceForwardingLoader("fwd_src.nope", "fwd_src", "json")
    with pytest.raises(ImportError):
        loader.load_module("fwd_src.nope")


def test_register_namespace_forwarding_inserts_finder_first():
    before = list(sys.meta_path)
    try:
        register_namespace_forwarding("fwd_ns_src", "json")
        first = sys.meta_path[0]
        assert isinstance(first, NamespaceForwardingFinder)
        assert (first.source_base, first.target_base) == ("fwd_ns_src", "json")
    finally:
        sys.meta_path[:] = before


@pytest.fixture
def forwarded(tmp_path, monkeypatch):
    """Forward ``fwd_old.sub`` to ``fwd_new``, a package that counts its runs."""
    files = {
        "fwd_old/__init__.py": "",
        "fwd_old/sub/__init__.py": "",
        "fwd_old/subway.py": "where = 'old'",
        "fwd_old/own/__init__.py": "import lkj; "
        "lkj.register_namespace_forwarding(__name__, 'fwd_new')",
        "fwd_new/__init__.py": "",
        "fwd_new/mod.py": "import builtins; builtins.fwd_runs.append(__name__)",
        "fwd_new/pkg/__init__.py": "",
        "fwd_new/pkg/fwd_old.py": "",
        "fwd_new/pkg/late.py": "def pkg():\n    from . import fwd_old\n    return fwd_old",
        "fwd_new/broken.py": "import fwd_no_such_module",
    }
    for name, text in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setattr(sys, "meta_path", list(sys.meta_path))
    runs = []
    monkeypatch.setattr("builtins.fwd_runs", runs, raising=False)
    register_namespace_forwarding("fwd_old.sub", "fwd_new")
    yield runs
    for name in [m for m in sys.modules if m.split(".")[0] in ("fwd_old", "fwd_new")]:
        del sys.modules[name]


@pytest.mark.parametrize(
    "names", [["fwd_old.sub.mod", "fwd_new.mod"], ["fwd_new.mod", "fwd_old.sub.mod"]]
)
def test_both_names_give_one_module_that_runs_once(forwarded, names):
    first, second = map(importlib.import_module, names)
    assert (
        first is second is sys.modules["fwd_old.sub.mod"] is sys.modules["fwd_new.mod"]
    )
    assert forwarded == ["fwd_new.mod"]
    assert first.__name__ == first.__spec__.name == "fwd_new.mod"
    assert importlib.reload(first) is first


@pytest.mark.filterwarnings("error")
def test_a_forwarded_package_and_its_modules_keep_their_own_names(forwarded):
    late = importlib.import_module("fwd_old.sub.pkg.late")
    inner = late.pkg()
    assert late.__package__ == late.__spec__.parent == "fwd_new.pkg"
    assert importlib.import_module("fwd_old.sub.pkg.fwd_old") is inner
    assert inner.__name__ == "fwd_new.pkg.fwd_old"


def test_only_whole_name_parts_are_forwarded(forwarded):
    assert importlib.import_module("fwd_old.subway").where == "old"


@pytest.mark.parametrize("name", ["nope", "broken"])
def test_a_target_that_cannot_be_imported_leaves_nothing_behind(forwarded, name):
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module(f"fwd_old.sub.{name}")
    assert not {f"fwd_old.sub.{name}", f"fwd_new.{name}"} & set(sys.modules)


def test_a_package_that_forwards_from_itself_can_be_reloaded(forwarded):
    source = importlib.import_module("fwd_old.own")
    assert importlib.reload(source) is source
    assert source.__name__ == source.__spec__.name == "fwd_old.own"
    assert importlib.import_module("fwd_old.own.mod").__name__ == "fwd_new.mod"


def test_a_dot_at_the_end_of_a_namespace_changes_nothing():
    finder = NamespaceForwardingFinder("fwd_src.", "json.")
    spec = finder.find_spec("fwd_src.decoder", None)
    assert importlib.util.module_from_spec(spec).__name__ == "json.decoder"
