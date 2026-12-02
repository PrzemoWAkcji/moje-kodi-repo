# -*- coding: utf-8 -*-
"""Instalator wtyczek/skórek z manifests/addons.json oraz plików APK dla Android TV."""

from __future__ import annotations

from pathlib import Path
from xml.etree import ElementTree as ET
import zipfile
import xbmc
import xbmcgui

from resources.libs import downloader, extractor, kodi_rpc, logger
from resources.libs.config import Config


def fetch_addons_manifest(cfg: Config) -> list[dict]:
    data = downloader.fetch_json(cfg.addons_url)
    if not data:
        return []
    addons = data.get("addons", [])
    return addons if isinstance(addons, list) else []


def fetch_apk_manifest(cfg: Config) -> list[dict]:
    data = downloader.fetch_json(cfg.apk_url)
    if not data:
        return []
    apks = data.get("apks", [])
    return apks if isinstance(apks, list) else []


def _detect_addon_id_from_zip(zip_path: Path) -> str | None:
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


def install_addon_from_manifest(cfg: Config, item_id: str) -> bool:
    items = fetch_addons_manifest(cfg)
    entry = next((a for a in items if str(a.get("id")) == str(item_id)), None)
    if not entry:
        xbmcgui.Dialog().ok(cfg.addon_name, "Nie znaleziono dodatku w manifeście addons.json.")
        return False

    name = str(entry.get("name", item_id))
    url = str(entry.get("url", "")).strip()
    if not url:
        # Próba instalacji bezpośrednio z aktywnych repozytoriów Kodi
        xbmc.executebuiltin(f"InstallAddon({item_id})")
        return True

    cfg.packages_dir.mkdir(parents=True, exist_ok=True)
    zip_dest = cfg.packages_dir / f"{item_id}.zip"
    if not downloader.download_file(url, zip_dest, title=f"Pobieranie: {name}", expected_sha256=str(entry.get("sha256", ""))):
        return False

    detected_id = _detect_addon_id_from_zip(zip_dest) or item_id
    ok, _ = extractor.extract_zip(zip_dest, cfg.addons_dir, title=f"Instalacja: {name}")
    zip_dest.unlink(missing_ok=True)
    if not ok:
        return False

    xbmc.executebuiltin("UpdateLocalAddons")
    xbmc.sleep(1000)
    kodi_rpc.set_addon_enabled(detected_id, True)
    logger.notify(cfg.addon_name, f"Zainstalowano: {name}")
    return True


def install_apk_from_manifest(cfg: Config, apk_id: str) -> bool:
    items = fetch_apk_manifest(cfg)
    entry = next((a for a in items if str(a.get("id")) == str(apk_id)), None)
    if not entry:
        xbmcgui.Dialog().ok(cfg.addon_name, "Nie znaleziono aplikacji APK w manifeście.")
        return False

    name = str(entry.get("name", apk_id))
    url = str(entry.get("url", "")).strip()
    if not url:
        xbmcgui.Dialog().ok(cfg.addon_name, "Brak adresu URL dla wybranego pliku APK.")
        return False

    dest_dir = cfg.downloads_dir()
    dest_file = dest_dir / f"{apk_id}.apk"

    if not downloader.download_file(url, dest_file, title=f"Pobieranie APK: {name}", expected_sha256=str(entry.get("sha256", ""))):
        return False

    xbmcgui.Dialog().ok(
        cfg.addon_name,
        f"Pobrano plik APK:\n{dest_file}\n\n"
        "Możesz go teraz zainstalować w menedżerze plików na swoim urządzeniu z Androidem.",
    )
    return True
