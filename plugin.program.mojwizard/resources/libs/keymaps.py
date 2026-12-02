# -*- coding: utf-8 -*-
"""Gotowe szablony mapowania pilota i klawiatury (userdata/keymaps/)."""

from __future__ import annotations

from pathlib import Path
import xbmc
import xbmcgui

from resources.libs import logger
from resources.libs.config import Config

KEYMAP_FILENAME = "mojwizard_remote.xml"

TV_REMOTE_KEYMAP = """<?xml version="1.0" encoding="UTF-8"?>
<keymap>
  <FullscreenVideo>
    <keyboard>
      <up>AudioNextLanguage</up>
      <down>NextSubtitle</down>
      <info>PlayerProcessInfo</info>
      <menu>OSD</menu>
    </keyboard>
  </FullscreenVideo>
  <global>
    <keyboard>
      <f>ActivateWindow(Favourites)</f>
      <w>RunAddon(plugin.program.mojwizard)</w>
    </keyboard>
  </global>
</keymap>
"""

SIMPLE_REMOTE_KEYMAP = """<?xml version="1.0" encoding="UTF-8"?>
<keymap>
  <FullscreenVideo>
    <remote>
      <red>AudioNextLanguage</red>
      <green>NextSubtitle</green>
      <yellow>ShowSubtitles</yellow>
      <blue>PlayerProcessInfo</blue>
    </remote>
  </FullscreenVideo>
  <global>
    <remote>
      <blue>ActivateWindow(Favourites)</blue>
    </remote>
  </global>
</keymap>
"""


def keymap_path(cfg: Config) -> Path:
    return cfg.keymaps_dir / KEYMAP_FILENAME


def apply_keymap_preset_dialog(cfg: Config) -> None:
    target = keymap_path(cfg)
    options = [
        ("Pilot TV (kolorowe przyciski: Audio / Napisy / Info / Ulubione)", SIMPLE_REMOTE_KEYMAP),
        ("Uniwersalny TV + Klawiatura (Góra=Audio, Dół=Napisy w wideo, F=Ulubione, W=Wizard)", TV_REMOTE_KEYMAP),
        ("Podgląd aktywnego szablonu", None),
        ("Usuń szablon Wizarda (przywróć domyślny układ)", "DELETE"),
    ]
    idx = xbmcgui.Dialog().select("Mapowanie pilota i klawiatury (keymaps)", [o[0] for o in options])
    if idx < 0:
        return

    choice = options[idx][1]
    if choice is None:
        if target.exists():
            logger.view_file(KEYMAP_FILENAME, target)
        else:
            xbmcgui.Dialog().ok(cfg.addon_name, "Szablon mapowania pilota nie jest jeszcze zainstalowany.")
        return

    if choice == "DELETE":
        if target.exists():
            target.unlink(missing_ok=True)
            xbmc.executebuiltin("Action(reloadkeymaps)")
            logger.notify(cfg.addon_name, "Usunięto własne mapowanie pilota")
        else:
            logger.notify(cfg.addon_name, "Brak aktywnego szablonu do usunięcia.")
        return

    cfg.keymaps_dir.mkdir(parents=True, exist_ok=True)
    target.write_text(choice, encoding="utf-8")
    xbmc.executebuiltin("Action(reloadkeymaps)")
    logger.notify(cfg.addon_name, "Zastosowano mapowanie pilota (reloadkeymaps)")
