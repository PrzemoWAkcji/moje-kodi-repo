# -*- coding: utf-8 -*-
"""Zgodność XML z Pythonem 3.8 (Kodi 21 na Windows/Android): zamiennik ET.indent."""

from __future__ import annotations

from xml.etree import ElementTree as ET


def indent(elem: ET.Element, space: str = "  ", level: int = 0) -> None:
    """Formatuje drzewo XML wcięciami; używa ET.indent, gdy jest dostępne (Python 3.9+)."""
    native = getattr(ET, "indent", None)
    if native is not None and level == 0:
        native(elem, space=space)
        return
    pad = "\n" + space * level
    children = list(elem)
    if children:
        if not elem.text or not elem.text.strip():
            elem.text = pad + space
        for child in children:
            indent(child, space, level + 1)
            if not child.tail or not child.tail.strip():
                child.tail = pad + space
        if not children[-1].tail or not children[-1].tail.strip():
            children[-1].tail = pad
    if level and (not elem.tail or not elem.tail.strip()):
        elem.tail = pad
