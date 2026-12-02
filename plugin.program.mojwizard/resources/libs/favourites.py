# -*- coding: utf-8 -*-
"""Menedżer Ulubionych (favourites.xml) inspirowany plugin.program.orderfavourites."""

from __future__ import annotations

from pathlib import Path
from xml.etree import ElementTree as ET

from resources.libs import xmlcompat
import xbmcgui

from resources.libs import logger
from resources.libs.config import Config


def load_favourites(fav_path: Path) -> list[ET.Element]:
    if not fav_path.exists():
        return []
    try:
        root = ET.parse(fav_path).getroot()
        return list(root.findall("favourite"))
    except ET.ParseError:
        return []


def save_favourites(fav_path: Path, items: list[ET.Element]) -> None:
    root = ET.Element("favourites")
    for el in items:
        root.append(el)
    xmlcompat.indent(root, space="    ")
    fav_path.parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(root).write(fav_path, encoding="utf-8", xml_declaration=True)


def manage_favourites_dialog(cfg: Config) -> None:
    """Pozwala zmieniać kolejność, nazwy oraz usuwać pozycje w favourites.xml pilotem."""
    items = load_favourites(cfg.favourites_xml)
    if not items:
        xbmcgui.Dialog().ok(cfg.addon_name, "Lista Ulubionych (favourites.xml) jest pusta.")
        return

    while items:
        labels = [f"{i + 1}. {el.attrib.get('name', '(bez nazwy)')}" for i, el in enumerate(items)]
        idx = xbmcgui.Dialog().select("Zarządzaj Ulubionymi (wybierz pozycję)", labels)
        if idx < 0:
            break

        chosen = items[idx]
        name = chosen.attrib.get("name", "(bez nazwy)")
        actions = [
            "Przesuń w górę",
            "Przesuń w dół",
            "Przesuń na samą górę",
            "Zmień nazwę",
            "[COLOR tomato]Usuń z Ulubionych[/COLOR]",
        ]
        act = xbmcgui.Dialog().select(f"Akcja dla: {name}", actions)
        if act < 0:
            continue

        if act == 0 and idx > 0:
            items[idx - 1], items[idx] = items[idx], items[idx - 1]
        elif act == 1 and idx < len(items) - 1:
            items[idx + 1], items[idx] = items[idx], items[idx + 1]
        elif act == 2 and idx > 0:
            item = items.pop(idx)
            items.insert(0, item)
        elif act == 3:
            new_name = xbmcgui.Dialog().input("Nowa nazwa", defaultt=name)
            if new_name:
                chosen.set("name", new_name)
        elif act == 4:
            if xbmcgui.Dialog().yesno(cfg.addon_name, f"Usunąć z Ulubionych:\n[B]{name}[/B]?"):
                items.pop(idx)
        else:
            continue

        save_favourites(cfg.favourites_xml, items)
        logger.notify(cfg.addon_name, "Zapisano zmiany w Ulubionych")
