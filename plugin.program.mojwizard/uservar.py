# -*- coding: utf-8 -*-
"""Konfiguracja bazowych adresów URL dla Wizarda (bez obfuskacji)."""

from __future__ import annotations

ADDON_TITLE = "[COLOR deepskyblue]Mój[/COLOR] [COLOR springgreen]Wizard[/COLOR] Kodi"
REPO_ID = "repository.mojekodi"

# Adres Twojego GitHub Pages — aktualizowany automatycznie przez build_repo.py z repo_config.json
BASE_URL = "https://przemowakcji.github.io/moje-kodi-repo"

BUILDS_MANIFEST_URL = f"{BASE_URL}/manifests/builds.json"
ADDONS_MANIFEST_URL = f"{BASE_URL}/manifests/addons.json"
APK_MANIFEST_URL = f"{BASE_URL}/manifests/apk.json"

# Kolory motywów menu Kodi
COLOR_PRIMARY = "deepskyblue"
COLOR_ACCENT = "springgreen"
COLOR_WARN = "gold"
COLOR_ERROR = "tomato"
COLOR_TEXT = "white"
