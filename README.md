# contextmenuhelper-folderextract

A [contextmenuhelper](https://github.com/rheard/contextmenuhelper) plugin that adds "Extract folder(s) here"
    to the "Python" submenu.

Like 7-Zip's "Extract Here", but for folders: it empties each selected folder into the folder it's in,
    then removes it. Everything is moved by Explorer itself, so you get the normal progress bar,
    and the normal "Replace or Skip" prompt when two files have the same name.

## Install

```bash
python -m pip install contextmenuhelper-folderextract
python -m contextmenuhelper register
```

#### Notes
 * A folder with a folder of the same name inside it (`Foo\Foo`, which you often get from extracting a zip)
    is handled: the inner `Foo` takes the outer one's place.
 * `desktop.ini` and `Thumbs.db` are deleted along with their folder instead of being moved up,
    since they only describe the folder they were in.
 * Windows' own folders, like your user folder, Documents or AppData, are never extracted,
    and neither is a folder that holds one,
    or a folder right inside your user folder, which is where apps keep folders like `.ssh`.
 * Links to folders (symlinks and junctions) are skipped, since extracting one would empty out wherever it points.
 * A shortcut to a folder gets the menu too, since Explorer shows a shortcut the menu of what it points to,
    and extracting it extracts that folder, into the folder that's holding it, not the one the shortcut is in.
 * If anything can't be moved, it stays where it was, and so does its folder.

## Development

With [contextmenuhelper](https://github.com/rheard/contextmenuhelper) checked out beside this folder:

```bash
uv venv
.venv\Scripts\activate
uv pip install -e ..\contextmenuhelper -e .[test]
python -m pytest
python -m ruff check .
```
