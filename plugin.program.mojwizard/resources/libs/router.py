# -*- coding: utf-8 -*-
"""Pomocnik budowania listy katalogu Kodi i parsowania argumentów URL."""

from __future__ import annotations

from typing import Optional
from urllib.parse import urlencode, parse_qsl
import xbmcgui
import xbmcplugin


class MenuHelper:
    """Tworzy elementy menu Kodi z użyciem nowoczesnego API ListItem."""

    def __init__(self, plugin_url: str, handle: int, default_icon: str = "", default_fanart: str = ""):
        self.plugin_url = plugin_url
        self.handle = handle
        self.default_icon = default_icon
        self.default_fanart = default_fanart

    def build_url(self, params: dict[str, str]) -> str:
        return f"{self.plugin_url}?{urlencode(params)}"

    def add_item(
        self,
        label: str,
        params: Optional[dict[str, str]] = None,
        is_folder: bool = False,
        icon: Optional[str] = None,
        fanart: Optional[str] = None,
        description: str = "",
    ) -> None:
        li = xbmcgui.ListItem(label=label, offscreen=True)
        li.setArt(
            {
                "icon": icon or self.default_icon,
                "thumb": icon or self.default_icon,
                "fanart": fanart or self.default_fanart,
            }
        )
        if description:
            li.setLabel2(description)
        url = self.build_url(params or {"mode": "noop"})
        xbmcplugin.addDirectoryItem(
            handle=self.handle,
            url=url,
            listitem=li,
            isFolder=is_folder,
        )

    def add_separator(self, title: str = "----------------------------------------") -> None:
        self.add_item(f"[COLOR gray]{title}[/COLOR]", {"mode": "noop"}, is_folder=False)

    def finish(self, cache_to_disc: bool = False) -> None:
        xbmcplugin.endOfDirectory(self.handle, succeeded=True, cacheToDisc=cache_to_disc)


def parse_params(query_string: str) -> dict[str, str]:
    """Konwertuje ciąg '?mode=...' z Kodi na słownik parametrów."""
    cleaned = query_string.lstrip("?")
    return dict(parse_qsl(cleaned, keep_blank_values=True))
