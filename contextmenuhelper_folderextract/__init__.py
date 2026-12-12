"""
Extract folder(s) here: a contextmenuhelper plugin.

Empties each selected folder into the folder that holds it, then removes it. It's 7-Zip's "Extract Here", for folders.
"""

from contextmenuhelper_folderextract.extract import Extract, Extraction, extract

#: The plugin's part of the Python submenu, which its entry point names
menu = [Extract]

__all__ = ["Extract", "Extraction", "extract", "menu"]
