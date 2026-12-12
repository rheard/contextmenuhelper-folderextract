"""
Extract folder(s) here: empty each selected folder into the folder that holds it, then remove it.

It's 7-Zip's "Extract Here", for folders. Everything moves in one IFileOperation, so a whole selection of folders gets
    one progress dialog, and Explorer's own "Replace or Skip" dialog for clashing names.
"""

from __future__ import annotations

import logging
import os
import stat

from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from contextmenuhelper import Command, CommandError, Target, fileops

if TYPE_CHECKING:
    from collections.abc import Iterable

log = logging.getLogger(__name__)

# Files Explorer keeps inside a folder to describe that folder. They go when the folder goes, rather than moving up to
#   describe the folder above (or clash with the copies of them from the other selected folders)
FOLDER_METADATA = frozenset({"desktop.ini", "thumbs.db"})

# The links that are folders only by pointing somewhere else: extracting one would empty out its target
_LINKS = frozenset({stat.IO_REPARSE_TAG_SYMLINK, stat.IO_REPARSE_TAG_MOUNT_POINT})


class Extract(Command):
    """Moves everything in each selected folder up a level, then removes the emptied folders"""

    title = "Extract folder(s) here"
    targets = (Target.FOLDERS,)
    icon = "imageres.dll,-5339"  # A folder with an arrow up out of it

    def run(self, paths: list[Path]) -> None:
        """
        Extract the selected folders.

        Args:
            paths: The selected folders.

        Raises:
            CommandError: If something went wrong that the user didn't choose, like a folder that had to be skipped.
        """
        result = extract(paths)
        if result.problems:
            raise CommandError("\n".join(result.problems))


@dataclass
class Extraction:
    """What extract() did"""

    #: The folders that were emptied and removed, by their original paths
    removed: list[Path] = field(default_factory=list)

    #: The folders still there, as they're named now: something stayed in them (skipped on a clash, stopped by an error,
    #:   or left when the user cancelled), or they couldn't be removed
    left: list[Path] = field(default_factory=list)

    #: What the user should hear about: folders that weren't touched and why, and anything else that went wrong
    problems: list[str] = field(default_factory=list)

    #: False if the user cancelled, or Windows stopped part of the move
    completed: bool = True


def extract(folders: Iterable[str | os.PathLike[str]], flags: int = fileops.DEFAULT_FLAGS) -> Extraction:
    """
    Move everything in each folder up into the folder that holds it, then remove the emptied folders.

    Args:
        folders: The folders to extract.
        flags: The IFileOperation flags, which decide what dialogs are shown. By default, the same ones Explorer shows.

    Returns:
        What happened.
    """
    result = Extraction()
    moving = _clear_the_way(_selected(folders, result), result)
    try:
        with fileops.FileOperation(flags) as operation:
            for folder in moving:
                try:
                    items = list(folder.iterdir())
                except OSError as exc:
                    result.problems.append(f'"{folder.name}" couldn\'t be read: {_reason(exc)}')
                    continue

                for item in items:
                    if item.name.casefold() in FOLDER_METADATA:
                        continue

                    try:
                        operation.move(item, folder.parent)
                    except OSError as exc:
                        result.problems.append(f'"{item}" couldn\'t be moved: {_reason(exc)}')

            log.info("Moving %d item(s) out of %d folder(s)", operation.queued, len(moving))
            result.completed = operation.perform()
    finally:
        _tidy_up(moving, result)

    log.info(
        "Removed %d folder(s), %d left, completed: %s", len(result.removed), len(result.left), result.completed,
    )
    return result


def _selected(folders: Iterable[str | os.PathLike[str]], result: Extraction) -> list[Path]:
    """The folders that can be extracted, each once. The rest go into result.problems"""
    chosen: dict[str, Path] = {}
    for given in folders:
        # Not resolve(), which would swap a link for its target, and extract that instead
        folder = Path(os.path.abspath(given))  # ruff: ignore[os-path-abspath]
        unusable = fileops.unusable_name(given)  # Which abspath() has just dropped, as Windows does
        if unusable:
            reason = f'Windows can\'t work with a name that ends in a dot or a space, as "{unusable}" does'
        else:
            reason = _why_not(folder)

        if reason:
            result.problems.append(f'"{folder.name or folder}" was skipped, since {reason}.')
        else:
            chosen.setdefault(os.path.normcase(folder), folder)

    # A folder inside another chosen folder moves up along with that one, so it isn't extracted itself. Explorer only
    #   selects folders side by side, but a search's results, or the command line, can hold both
    inside = {key for key in chosen for other in chosen if key.startswith(other.rstrip(os.sep) + os.sep)}
    for key in inside:
        folder = chosen.pop(key)
        result.problems.append(f'"{folder.name}" was skipped, since a folder it\'s in was extracted.')

    return list(chosen.values())


def _why_not(folder: Path) -> str | None:
    """Why a folder can't be extracted, or None if it can"""
    if folder.parent == folder:
        return "it's a whole drive"

    if fileops.is_special_folder(folder):
        return "it's one of Windows' own folders, like Documents or AppData, or holds one"

    try:
        info = folder.lstat()
    except FileNotFoundError:
        return "it isn't there anymore"
    except OSError as exc:
        return _reason(exc)

    if info.st_reparse_tag in _LINKS:
        return "it's a link to another folder"

    if not stat.S_ISDIR(info.st_mode):
        return "it isn't a folder"

    if _same_folder(folder.parent, Path.home()):
        # Where apps keep folders of their own, like .ssh, and where sync roots like Dropbox go: emptying one of those
        #   into the user folder would leave its contents where nothing would find them
        return "it's right inside your user folder, where Windows and apps keep folders of their own"

    lookalike = _lookalike(folder)
    if lookalike:
        return f'Windows can\'t tell it apart from "{lookalike}", beside it'

    return None


def _same_folder(one: Path, other: Path) -> bool:
    """Whether two paths are the same folder, however each was reached"""
    try:
        return one.samefile(other)
    except OSError:
        return False


def _lookalike(folder: Path) -> str | None:
    """
    Look beside a folder for something with the folder's name, plus dots or spaces on the end.

    Windows drops those from the end of a name, so Explorer hands over "foo" for "foo.", and nothing can say which of
        the two was meant.

    Returns:
        The lookalike's name, or None if there isn't one.
    """
    name = folder.name.casefold()
    try:
        with os.scandir(folder.parent) as entries:
            for entry in entries:
                if entry.name.casefold() != name and entry.name.rstrip(". ").casefold() == name:
                    return entry.name
    except OSError:
        return None

    return None


def _clear_the_way(folders: list[Path], result: Extraction) -> dict[Path, Path]:
    r"""
    Rename out of the way any folder that something moving up would land on.

    The usual case is Foo\Foo, from an archive whose top folder is Foo being extracted into a folder called Foo: moving
        the inner Foo up lands it exactly where the outer one is. Renaming the outer one first leaves the name free, and
        it's removed once it's empty anyway. The same goes for a folder whose name turns up in another selected folder
        beside it.

    Returns:
        Each folder to extract, as it's named now, mapped to its original path.
    """
    by_parent: defaultdict[Path, list[Path]] = defaultdict(list)
    for folder in folders:
        by_parent[folder.parent].append(folder)

    moving: dict[Path, Path] = {}
    for siblings in by_parent.values():
        arriving: set[str] = set()  # The names of everything moving up into this parent
        readable = []
        for folder in siblings:
            names = _names_inside(folder, result)
            if names is not None:
                arriving |= names
                readable.append(folder)

        for folder in readable:
            if folder.name.casefold() not in arriving:
                moving[folder] = folder
                continue

            try:
                renamed = folder.rename(_spare_name(folder, arriving))
            except OSError as exc:
                result.problems.append(
                    f'"{folder.name}" was skipped, since something inside has the same name, and the folder couldn\'t '
                    f"be renamed out of its way: {_reason(exc)}",
                )
                continue

            log.info("Renamed %s to %s, out of the way", folder, renamed.name)
            moving[renamed] = folder

    return moving


def _names_inside(folder: Path, result: Extraction) -> set[str] | None:
    """The casefolded names of what will move out of a folder, or None, and a problem, if it can't be read"""
    try:
        return {item.name.casefold() for item in folder.iterdir()} - FOLDER_METADATA
    except OSError as exc:
        result.problems.append(f'"{folder.name}" was skipped, since it couldn\'t be read: {_reason(exc)}')
        return None


def _spare_name(folder: Path, taken: set[str]) -> Path:
    """A name beside folder for it to step aside to, which clashes with nothing there or on its way"""
    number = 1
    while True:
        suffix = " (extracting)" if number == 1 else f" (extracting {number})"
        candidate = folder.with_name(folder.name + suffix)
        if candidate.name.casefold() not in taken and not os.path.lexists(candidate):
            return candidate

        number += 1


def _tidy_up(moving: dict[Path, Path], result: Extraction) -> None:
    """Remove the emptied folders, and give back the names of the ones that were renamed but are still there"""
    for folder, original in moving.items():
        in_use = _drop_metadata(folder)
        if in_use:
            names = " and ".join(in_use)
            result.problems.append(f'"{original.name}" was emptied, but it\'s still there: Windows is using {names}.')
        elif _empty(folder):
            try:
                folder.chmod(stat.S_IWRITE)  # Explorer makes a folder it has customized read-only, which rmdir refuses
                folder.rmdir()
            except OSError as exc:
                result.problems.append(f'"{original.name}" was emptied, but couldn\'t be removed: {_reason(exc)}')
            else:
                result.removed.append(original)
                continue

        # Still there: something stayed in it (skipped on a clash, stopped by an error, or left when the user
        #   cancelled), or it couldn't be removed
        if folder == original:
            result.left.append(folder)
            continue

        try:
            result.left.append(folder.rename(original))
        except OSError:
            result.left.append(folder)
            result.problems.append(
                f'Some of "{original.name}" was left behind, in "{folder.name}": its old name is taken now.',
            )


def _empty(folder: Path) -> bool:
    try:
        return not any(folder.iterdir())
    except OSError:
        return False


def _drop_metadata(folder: Path) -> list[str]:
    """
    Delete the desktop.ini and Thumbs.db left in a folder, when nothing else is left in it.

    Returns:
        The names of any that couldn't be deleted, like a Thumbs.db Explorer still has open.
    """
    try:
        items = list(folder.iterdir())
    except OSError:
        return []

    if not items or any(item.name.casefold() not in FOLDER_METADATA for item in items):
        return []

    in_use = []
    for item in items:
        try:
            item.chmod(stat.S_IWRITE)  # desktop.ini is often read-only
            item.unlink()
        except OSError:
            in_use.append(item.name)

    return in_use


def _reason(exc: OSError) -> str:
    """What an OSError says went wrong, for a message"""
    return exc.strerror or str(exc)
