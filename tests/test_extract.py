from __future__ import annotations

import _winapi  # ruff: ignore[import-private-name] - the way to make a junction without admin rights
import os
import stat

from pathlib import Path

import pytest

from contextmenuhelper import CommandError, fileops

from contextmenuhelper_folderextract import Extract, extract
from contextmenuhelper_folderextract.extract import (
    _why_not,  # ruff: ignore[import-private-name] - a whole drive is too big to try extract() on
)

def make(root: Path, spec: dict) -> None:
    """Build a tree under root from nested dicts: a dict is a folder, and a string is a file's text"""
    root.mkdir(parents=True, exist_ok=True)
    for name, content in spec.items():
        if isinstance(content, dict):
            make(root / name, content)
        else:
            (root / name).write_text(content, encoding="utf-8")


def tree(root: Path) -> dict:
    """Read a tree back, in the shape make() takes"""
    return {
        child.name: tree(child) if child.is_dir() else child.read_text(encoding="utf-8") for child in root.iterdir()
    }


def run(*folders: Path | str):
    """Extract some folders, without any dialogs"""
    return extract(folders, flags=fileops.NO_UI)


def test_one_folder(tmp_path):
    make(tmp_path, {"A": {"a.txt": "a", "sub": {"b.txt": "b"}}, "other.txt": "o"})
    result = run(tmp_path / "A")
    assert tree(tmp_path) == {"a.txt": "a", "sub": {"b.txt": "b"}, "other.txt": "o"}
    assert result.removed == [tmp_path / "A"]
    assert result.left == []
    assert result.problems == []
    assert result.completed


def test_several_folders(tmp_path):
    make(tmp_path, {"A": {"a.txt": "a"}, "B": {"b.txt": "b", "sub": {}}, "C": {}})
    result = run(tmp_path / "A", tmp_path / "B", tmp_path / "C")
    assert tree(tmp_path) == {"a.txt": "a", "b.txt": "b", "sub": {}}
    assert sorted(result.removed) == [tmp_path / "A", tmp_path / "B", tmp_path / "C"]


def test_a_folder_holding_its_namesake(tmp_path):
    make(tmp_path, {"Foo": {"Foo": {"x.txt": "x"}, "y.txt": "y"}})
    result = run(tmp_path / "Foo")
    assert tree(tmp_path) == {"Foo": {"x.txt": "x"}, "y.txt": "y"}
    assert result.removed == [tmp_path / "Foo"]
    assert result.problems == []


def test_a_namesake_in_another_case(tmp_path):
    make(tmp_path, {"Foo": {"FOO": {"x.txt": "x"}}})
    run(tmp_path / "Foo")
    assert tree(tmp_path) == {"FOO": {"x.txt": "x"}}


def test_a_namesake_from_a_sibling(tmp_path):
    make(tmp_path, {"A": {"B": {"x.txt": "x"}}, "B": {"y.txt": "y"}})
    result = run(tmp_path / "A", tmp_path / "B")
    assert tree(tmp_path) == {"B": {"x.txt": "x"}, "y.txt": "y"}
    assert result.problems == []


def test_folder_metadata_goes_with_its_folder(tmp_path):
    make(
        tmp_path,
        {"A": {"desktop.ini": "[.ShellClassInfo]", "Thumbs.db": "", "a.txt": "a"}, "B": {"desktop.ini": "[x]"}},
    )
    (tmp_path / "A" / "desktop.ini").chmod(stat.S_IREAD)  # Read-only, as it often is
    result = run(tmp_path / "A", tmp_path / "B")
    assert tree(tmp_path) == {"a.txt": "a"}
    assert len(result.removed) == 2


def test_a_folder_inside_another_selected_one(tmp_path):
    make(tmp_path, {"A": {"B": {"x.txt": "x"}, "a.txt": "a"}})
    result = run(tmp_path / "A", tmp_path / "A" / "B")
    assert tree(tmp_path) == {"B": {"x.txt": "x"}, "a.txt": "a"}
    assert result.problems == ['"B" was skipped, since a folder it\'s in was extracted.']


def test_what_isnt_a_folder_is_skipped(tmp_path):
    make(tmp_path, {"file.txt": "f", "target": {"t.txt": "t"}})
    _winapi.CreateJunction(str(tmp_path / "target"), str(tmp_path / "junction"))
    result = run(tmp_path / "file.txt", tmp_path / "junction", tmp_path / "missing")
    assert result.problems == [
        '"file.txt" was skipped, since it isn\'t a folder.',
        '"junction" was skipped, since it\'s a link to another folder.',
        '"missing" was skipped, since it isn\'t there anymore.',
    ]
    assert tree(tmp_path / "target") == {"t.txt": "t"}
    assert (tmp_path / "junction").exists()
    assert (tmp_path / "file.txt").exists()


def test_a_drive_is_never_extracted():
    assert _why_not(Path("C:\\")) == "it's a whole drive"


def test_windows_own_folders_are_never_extracted():
    """Tried with _why_not() alone: these are too precious to try extract() on"""
    reason = "it's one of Windows' own folders, like Documents or AppData, or holds one"
    assert _why_not(Path.home()) == reason
    assert _why_not(Path.home() / "AppData") == reason  # Not one of them itself, but it holds three
    assert _why_not(Path(os.environ["SYSTEMROOT"])) == reason


def test_a_folder_right_inside_the_user_folder_is_skipped(tmp_path, monkeypatch):
    """Like .ssh, or Dropbox: emptied into the user folder, their contents would be lost among its own"""
    make(tmp_path, {".ssh": {"config": "c"}})
    monkeypatch.setenv("USERPROFILE", str(tmp_path))  # Path.home()
    result = run(tmp_path / ".ssh")
    assert tree(tmp_path) == {".ssh": {"config": "c"}}
    reason = "it's right inside your user folder, where Windows and apps keep folders of their own"
    assert result.problems == [f'".ssh" was skipped, since {reason}.']


def test_a_customized_folder_is_removed_too(tmp_path):
    """Explorer makes a folder it has customized read-only, which rmdir won't remove until that's cleared"""
    make(tmp_path, {"Album": {"desktop.ini": "[.ShellClassInfo]", "song.txt": "la"}})
    (tmp_path / "Album").chmod(stat.S_IREAD)
    result = run(tmp_path / "Album")
    assert tree(tmp_path) == {"song.txt": "la"}
    assert result.removed == [tmp_path / "Album"]
    assert result.problems == []


def test_a_customized_folder_holding_its_namesake(tmp_path):
    make(tmp_path, {"Foo": {"Foo": {"x.txt": "x"}}})
    (tmp_path / "Foo").chmod(stat.S_IREAD)
    result = run(tmp_path / "Foo")
    assert tree(tmp_path) == {"Foo": {"x.txt": "x"}}
    assert result.problems == []


def test_a_folder_that_stepped_aside_gets_its_name_back_if_the_move_is_cancelled(tmp_path, monkeypatch):
    make(tmp_path, {"Foo": {"Foo": {"x.txt": "x"}, "y.txt": "y"}})
    monkeypatch.setattr(fileops.FileOperation, "perform", lambda _operation: False)  # As if Cancel were clicked
    result = run(tmp_path / "Foo")
    assert tree(tmp_path) == {"Foo": {"Foo": {"x.txt": "x"}, "y.txt": "y"}}
    assert result.left == [tmp_path / "Foo"]
    assert not result.completed
    assert result.problems == []


def test_a_name_ending_in_a_dot_is_refused(tmp_path):
    """Windows would quietly drop the dot, and extract "Foo" instead"""
    make(tmp_path, {"Foo": {"x.txt": "x"}})
    result = run(f"{tmp_path / 'Foo'}.")
    assert tree(tmp_path) == {"Foo": {"x.txt": "x"}}
    assert result.problems == [
        '"Foo" was skipped, since Windows can\'t work with a name that ends in a dot or a space, as "Foo." does.',
    ]


def test_a_folder_in_a_folder_whose_name_ends_in_a_dot_is_refused(tmp_path):
    r"""Windows would drop the dot from Data., and extract Data\Foo, which nobody chose"""
    make(tmp_path, {"Data": {"Foo": {"innocent.txt": "i"}}})
    result = run(tmp_path / "Data." / "Foo")
    assert tree(tmp_path) == {"Data": {"Foo": {"innocent.txt": "i"}}}
    assert result.problems == [
        '"Foo" was skipped, since Windows can\'t work with a name that ends in a dot or a space, as "Data." does.',
    ]


def test_a_folder_whose_thumbnails_are_in_use_is_reported(tmp_path):
    """Explorer often keeps Thumbs.db open, which leaves a folder that looks empty, and that has to be said"""
    make(tmp_path, {"Album": {"song.txt": "la", "Thumbs.db": "thumbnails"}})
    with (tmp_path / "Album" / "Thumbs.db").open():  # Open, it can't be deleted
        result = run(tmp_path / "Album")

    assert tree(tmp_path) == {"song.txt": "la", "Album": {"Thumbs.db": "thumbnails"}}
    assert result.left == [tmp_path / "Album"]
    assert result.problems == ['"Album" was emptied, but it\'s still there: Windows is using Thumbs.db.']


def test_a_folder_with_a_lookalike_beside_it_is_skipped(tmp_path):
    """Explorer hands over "Foo" for "Foo." too, so with both there, there's no telling which was meant"""
    make(tmp_path, {"Foo": {"x.txt": "x"}})
    lookalike = f"\\\\?\\{tmp_path / 'Foo.'}"  # Only a \\?\ path can make a name like that
    Path(lookalike).mkdir()
    try:
        result = run(tmp_path / "Foo")
        assert result.problems == ['"Foo" was skipped, since Windows can\'t tell it apart from "Foo.", beside it.']
        assert (tmp_path / "Foo" / "x.txt").exists()
    finally:
        Path(lookalike).rmdir()


def test_a_folder_that_cant_step_aside_is_skipped(tmp_path):
    make(tmp_path, {"Foo": {"Foo": {"x.txt": "x"}, "locked.txt": "l"}})
    with (tmp_path / "Foo" / "locked.txt").open():  # A folder with an open file in it can't be renamed
        result = run(tmp_path / "Foo")

    assert tree(tmp_path) == {"Foo": {"Foo": {"x.txt": "x"}, "locked.txt": "l"}}
    assert result.removed == []
    assert len(result.problems) == 1
    assert result.problems[0].startswith('"Foo" was skipped, since something inside has the same name')


def test_what_cant_move_keeps_its_folder(tmp_path):
    make(tmp_path, {"A": {"a.txt": "a", "b.txt": "b"}})
    with (tmp_path / "A" / "a.txt").open():  # Open files can't be moved
        result = run(tmp_path / "A")

    assert (tmp_path / "A" / "a.txt").read_text() == "a"
    assert result.left == [tmp_path / "A"]
    assert result.removed == []


def test_the_command_reports_what_was_skipped(tmp_path):
    make(tmp_path, {"file.txt": "f"})
    with pytest.raises(CommandError, match=r"file\.txt"):
        Extract().run([tmp_path / "file.txt"])
