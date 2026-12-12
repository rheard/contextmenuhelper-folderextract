from __future__ import annotations

from contextmenuhelper.plugins import discover, find

from contextmenuhelper_folderextract import Extract

def test_contextmenuhelper_finds_the_plugin():
    """Once installed, the entry point is all contextmenuhelper needs to find the plugin and its command"""
    plugins = {plugin.id: plugin for plugin in discover()}
    assert plugins["folderextract"].dist == "contextmenuhelper-folderextract"
    assert list(plugins["folderextract"].commands()) == [Extract]


def test_the_menu_runs_the_right_command():
    """The menu runs `contextmenuhelper run folderextract.extract`, which has to come back to Extract"""
    assert find("folderextract.extract")[1] is Extract
