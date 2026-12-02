# -*- coding: utf-8 -*-
"""Zachowywanie i przywracanie ustawień wybranych wtyczek oraz plików userdata (Save Data)."""

from __future__ import annotations

from pathlib import Path
import shutil
import tempfile
import zipfile
import xbmcgui

from resources.libs import extractor, kodi_rpc, logger
from resources.libs.config import Config


def _copy_tree(src: Path, dst: Path) -> None:
    """Kopiuje katalog bez uprawnień i dat (Android odrzuca chmod/utime w części katalogów)."""
    src = Path(src)
    dst = Path(dst)
    for item in src.rglob("*"):
        target = dst / item.relative_to(src)
        if item.is_dir():
            target.mkdir(parents=True, exist_ok=True)
        elif item.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(item, target)


def export_savedata_temp(cfg: Config) -> Path:
    """Kopiuje chronione pliki konfiguracyjne i addon_data do katalogu tymczasowego."""
    # Katalog tymczasowy Kodi (special://temp), a nie systemowy: na Androidzie systemowy cache
    # aplikacji odrzuca zapis (PermissionError przy sources.xml). Kopiujemy bez metadanych
    # (copyfile), bo kopiowanie uprawnień/dat też kończy się tam błędem.
    cfg.temp_dir.mkdir(parents=True, exist_ok=True)
    stash = Path(tempfile.mkdtemp(prefix="mojwizard_savedata_", dir=str(cfg.temp_dir)))

    userdata_stash = stash / "userdata"
    userdata_stash.mkdir(parents=True, exist_ok=True)

    file_flags = (
        ("keep_sources", cfg.sources_xml),
        ("keep_favourites", cfg.favourites_xml),
        ("keep_advancedsettings", cfg.advanced_xml),
    )
    for flag, src_file in file_flags:
        if cfg.get_bool(flag) and src_file.exists():
            shutil.copyfile(src_file, userdata_stash / src_file.name)

    if cfg.get_bool("keep_keymaps") and cfg.keymaps_dir.exists():
        _copy_tree(cfg.keymaps_dir, userdata_stash / "keymaps")

    addon_stash = userdata_stash / "addon_data"
    addon_stash.mkdir(parents=True, exist_ok=True)
    for addon_id in cfg.saved_addon_ids():
        src_dir = cfg.addon_data_dir / addon_id
        if src_dir.exists() and src_dir.is_dir():
            _copy_tree(src_dir, addon_stash / addon_id)

    return stash


def restore_savedata_temp(cfg: Config, stash: Path, cleanup: bool = True) -> None:
    """Przywraca wcześniej zabezpieczone dane z katalogu tymczasowego do userdata."""
    userdata_stash = stash / "userdata"
    if userdata_stash.exists():
        _copy_tree(userdata_stash, cfg.userdata)
    if cleanup:
        shutil.rmtree(stash, ignore_errors=True)


def export_savedata_zip(cfg: Config) -> Path | None:
    """Zapisuje paczkę Save Data jako ZIP w folderze kopii zapasowych."""
    stash = export_savedata_temp(cfg)
    out_zip = cfg.backup_dir / "savedata_kodi21.zip"
    try:
        with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for item in stash.rglob("*"):
                if item.is_file():
                    zf.write(item, item.relative_to(stash).as_posix())
        logger.notify(cfg.addon_name, f"Zapisano dane: {out_zip.name}")
        return out_zip
    except OSError as exc:
        xbmcgui.Dialog().ok(cfg.addon_name, f"Błąd zapisu danych:\n{exc}")
        return None
    finally:
        shutil.rmtree(stash, ignore_errors=True)


def import_savedata_zip(cfg: Config) -> bool:
    """Przywraca dane z pliku savedata_kodi21.zip lub wskazanego archiwum."""
    default_zip = cfg.backup_dir / "savedata_kodi21.zip"
    if default_zip.exists():
        ok, count = extractor.extract_zip(default_zip, cfg.home, "Przywracanie Save Data")
        if ok:
            logger.notify(cfg.addon_name, f"Przywrócono {count} plików Save Data")
        return ok
    chosen = xbmcgui.Dialog().browse(1, "Wybierz plik Save Data (.zip)", "files", ".zip")
    if not chosen:
        return False
    ok, count = extractor.extract_zip(Path(chosen), cfg.home, "Przywracanie Save Data")
    if ok:
        logger.notify(cfg.addon_name, f"Przywrócono {count} plików Save Data")
    return ok


def manage_saved_addons_dialog(cfg: Config) -> None:
    """Pozwala wybrać z listy zainstalowanych wtyczek te, których dane mają być chronione."""
    addons = kodi_rpc.get_addons()
    if not addons:
        if cfg.addon_data_dir.exists():
            ids = sorted(d.name for d in cfg.addon_data_dir.iterdir() if d.is_dir())
            addons = [{"addonid": aid, "name": aid} for aid in ids]
    if not addons:
        xbmcgui.Dialog().ok(cfg.addon_name, "Nie znaleziono żadnych wtyczek.")
        return

    addons = sorted(addons, key=lambda a: (a.get("name") or a["addonid"]).lower())
    current = set(cfg.saved_addon_ids())
    labels = [f"{a.get('name', a['addonid'])} ({a['addonid']})" for a in addons]
    preselect = [i for i, a in enumerate(addons) if a["addonid"] in current]

    selected = xbmcgui.Dialog().multiselect(
        "Wybierz wtyczki chronione podczas aktualizacji",
        labels,
        preselect=preselect,
    )
    if selected is None:
        return
    new_ids = [addons[i]["addonid"] for i in selected]
    cfg.set_setting("saved_addons", ",".join(new_ids))
    logger.notify(cfg.addon_name, f"Chronione wtyczki: {len(new_ids)}")
