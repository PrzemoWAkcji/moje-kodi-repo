# -*- coding: utf-8 -*-
"""Zarządzanie własną listą dodatkowych repozytoriów ZIP i wtyczek użytkownika ('Moje repozytoria')."""

from __future__ import annotations

import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import xbmcgui

from resources.libs import downloader, logger, recipe
from resources.libs.config import Config


def _split_csv(raw: str) -> list[str]:
    return [item.strip() for item in re.split(r"[,;\n]+", raw or "") if item.strip()]


def get_custom_repo_urls(cfg: Config) -> list[str]:
    return _split_csv(cfg.get_setting("custom_repos"))


def get_custom_addon_ids(cfg: Config) -> list[str]:
    return _split_csv(cfg.get_setting("custom_addons"))


def _save_list(cfg: Config, key: str, items: list[str]) -> None:
    cfg.set_setting(key, ",".join(items))


def _detect_repo_id_from_zip(zip_path: Path) -> str | None:
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            for name in zf.namelist():
                parts = name.replace("\\", "/").strip("/").split("/")
                if len(parts) == 2 and parts[1] == "addon.xml":
                    root = ET.fromstring(zf.read(name))
                    return root.attrib.get("id")
    except Exception:
        return None
    return None


def custom_repos_as_recipe_entries(cfg: Config) -> list[dict]:
    """Konwertuje zapisane adresy ZIP użytkownika na wpisy dla recipe.install_repositories."""
    entries: list[dict] = []
    for idx, url in enumerate(get_custom_repo_urls(cfg), start=1):
        entries.append({"id": f"custom.repo.{idx}", "url": url, "detect_id": True})
    return entries


def add_custom_repo_dialog(cfg: Config) -> None:
    url = xbmcgui.Dialog().input("Podaj pełny adres URL pliku ZIP repozytorium (https://...)")
    url = (url or "").strip()
    if not url:
        return
    if not url.lower().startswith(("http://", "https://")):
        xbmcgui.Dialog().ok(cfg.addon_name, "Adres musi zaczynać się od http:// lub https://")
        return
    items = get_custom_repo_urls(cfg)
    if url not in items:
        items.append(url)
        _save_list(cfg, "custom_repos", items)
        logger.notify(cfg.addon_name, "Dodano repozytorium do Moich repozytoriów")


def add_custom_addon_dialog(cfg: Config) -> None:
    addon_id = xbmcgui.Dialog().input("Podaj ID dodatku (np. plugin.video.nazwa)")
    addon_id = (addon_id or "").strip()
    if not addon_id:
        return
    items = get_custom_addon_ids(cfg)
    if addon_id not in items:
        items.append(addon_id)
        _save_list(cfg, "custom_addons", items)
        logger.notify(cfg.addon_name, f"Dodano {addon_id}")


def remove_custom_item_dialog(cfg: Config) -> None:
    repos = get_custom_repo_urls(cfg)
    addons = get_custom_addon_ids(cfg)
    choices = [f"[Repo ZIP] {u}" for u in repos] + [f"[Dodatek] {a}" for a in addons]
    if not choices:
        xbmcgui.Dialog().ok(cfg.addon_name, "Lista Moich repozytoriów i dodatków jest pusta.")
        return
    idx = xbmcgui.Dialog().select("Usuń z Moich repozytoriów", choices)
    if idx < 0:
        return
    if idx < len(repos):
        removed = repos.pop(idx)
        _save_list(cfg, "custom_repos", repos)
    else:
        removed = addons.pop(idx - len(repos))
        _save_list(cfg, "custom_addons", addons)
    logger.notify(cfg.addon_name, f"Usunięto: {removed}")


def install_custom_now(cfg: Config) -> None:
    repos = custom_repos_as_recipe_entries(cfg)
    addons = get_custom_addon_ids(cfg)
    if not repos and not addons:
        xbmcgui.Dialog().ok(
            cfg.addon_name,
            "Nie masz jeszcze zapisanych własnych repozytoriów ani dodatków.\n"
            "Dodaj je tutaj, aby instalowały się automatycznie z buildem i po resecie.",
        )
        return
    installed, errors = recipe.run_recipe(
        cfg,
        {"repositories": repos, "addons": addons, "skin": ""},
    )
    if errors:
        xbmcgui.Dialog().textviewer(
            "Moje repozytoria — raport",
            "Zainstalowano: " + (", ".join(installed) or "brak") + "\n\nUwagi:\n" + "\n".join(f"- {e}" for e in errors),
        )
    else:
        logger.notify(cfg.addon_name, f"Zainstalowano własne dodatki ({len(installed)})")
