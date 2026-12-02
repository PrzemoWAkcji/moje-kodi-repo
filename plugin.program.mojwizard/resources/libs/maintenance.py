# -*- coding: utf-8 -*-
"""Konserwacja Kodi 21 Omega: czyszczenie cache, pakietów, miniatur, baz danych i Fresh Start."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
import re
import shutil
import sqlite3
import time
import xbmc
import xbmcgui

from resources.libs import kodi_rpc, logger, savedata
from resources.libs.config import Config, format_size

DB_NAME_RE = re.compile(r"^([A-Za-z]+?)(\d+)\.db$")
DEFAULT_PROTECTED_ADDONS = {"xbmc.core", "metadata.themoviedb.org.python"}


def dir_size(path: Path) -> int:
    """Oblicza łączny rozmiar plików w katalogu (w bajtach)."""
    if not path.exists():
        return 0
    total = 0
    for item in path.rglob("*"):
        if item.is_file():
            try:
                total += item.stat().st_size
            except OSError:
                pass
    return total


def find_latest_dbs(db_dir: Path) -> dict[str, Path]:
    """Dynamicznie wyszukuje najnowsze wersje baz SQLite w Kodi (np. Textures13.db, MyVideos131.db)."""
    latest: dict[str, tuple[int, Path]] = {}
    if not db_dir.exists():
        return {}
    for entry in db_dir.iterdir():
        if not entry.is_file():
            continue
        match = DB_NAME_RE.match(entry.name)
        if not match:
            continue
        prefix, num_str = match.group(1), match.group(2)
        num = int(num_str)
        if prefix not in latest or num > latest[prefix][0]:
            latest[prefix] = (num, entry)
    return {k: v[1] for k, v in latest.items()}


def clear_cache(cfg: Config, silent: bool = False) -> int:
    """Czyści katalog temp (z pominięciem aktywnego loga) i zwraca liczbę usuniętych bajtów."""
    removed_bytes = 0
    if not cfg.temp_dir.exists():
        return 0
    skip_names = {"kodi.log", "xbmc.log", "kodi.old.log", "commoncache.db", "commoncache.socket"}
    for item in list(cfg.temp_dir.iterdir()):
        if item.name in skip_names or item.name.startswith("StorageServer"):
            continue
        try:
            if item.is_dir():
                removed_bytes += dir_size(item)
                shutil.rmtree(item, ignore_errors=True)
            else:
                removed_bytes += item.stat().st_size
                item.unlink(missing_ok=True)
        except OSError:
            pass
    logger.write_wizlog(cfg, f"Wyczyszczono cache: {format_size(removed_bytes)}")
    if not silent:
        logger.notify(cfg.addon_name, f"Wyczyszczono Cache: {format_size(removed_bytes)}")
    return removed_bytes


def clear_packages(cfg: Config, silent: bool = False) -> int:
    """Usuwa pobrane archiwa .zip z folderu packages/."""
    removed_bytes = 0
    if not cfg.packages_dir.exists():
        return 0
    for item in list(cfg.packages_dir.iterdir()):
        try:
            if item.is_file():
                removed_bytes += item.stat().st_size
                item.unlink(missing_ok=True)
            elif item.is_dir():
                removed_bytes += dir_size(item)
                shutil.rmtree(item, ignore_errors=True)
        except OSError:
            pass
    logger.write_wizlog(cfg, f"Wyczyszczono pakiety: {format_size(removed_bytes)}")
    if not silent:
        logger.notify(cfg.addon_name, f"Wyczyszczono Pakiety: {format_size(removed_bytes)}")
    return removed_bytes


def clear_crash_logs(cfg: Config, silent: bool = False) -> int:
    """Usuwa stare logi (kodi.old.log, crashlogi i zrzuty)."""
    removed_bytes = 0
    patterns = ("kodi.old.log", "xbmc.old.log", "*.dmp", "*crash*.log", "*stacktrace*")
    for dir_path in {cfg.log_dir, cfg.temp_dir, cfg.home}:
        if not dir_path.exists():
            continue
        for pat in patterns:
            for item in dir_path.glob(pat):
                if item.is_file():
                    try:
                        removed_bytes += item.stat().st_size
                        item.unlink(missing_ok=True)
                    except OSError:
                        pass
    if not silent:
        logger.notify(cfg.addon_name, f"Usunięto stare logi: {format_size(removed_bytes)}")
    return removed_bytes


def clear_old_thumbnails(cfg: Config, days: int | None = None, silent: bool = False) -> tuple[int, int]:
    """Usuwa miniatury nieużywane od N dni na podstawie Textures*.db (lub mtime plików)."""
    age_options = (7, 14, 30, 60, 90)
    if days is None:
        idx_str = cfg.get_setting("thumbs_max_age_days") or "2"
        try:
            days = age_options[int(idx_str)]
        except (ValueError, IndexError):
            days = 30

    cutoff_dt = datetime.now() - timedelta(days=days)
    cutoff_str = cutoff_dt.strftime("%Y-%m-%d %H:%M:%S")
    cutoff_ts = time.time() - (days * 86400)

    removed_files = 0
    removed_bytes = 0
    dbs = find_latest_dbs(cfg.database_dir)
    tex_db = dbs.get("Textures")

    if tex_db and tex_db.exists():
        try:
            conn = sqlite3.connect(str(tex_db))
            cur = conn.cursor()
            cur.execute(
                """
                SELECT t.id, t.cachedurl
                FROM texture t
                LEFT JOIN sizes s ON s.idtexture = t.id
                WHERE s.lastusetime IS NULL OR s.lastusetime < ?
                """,
                (cutoff_str,),
            )
            rows = cur.fetchall()
            ids_to_delete = []
            for tex_id, cachedurl in rows:
                ids_to_delete.append((tex_id,))
                if cachedurl:
                    thumb_file = cfg.thumbnails_dir / cachedurl.replace("\\", "/").lstrip("/")
                    if thumb_file.exists() and thumb_file.is_file():
                        try:
                            removed_bytes += thumb_file.stat().st_size
                            thumb_file.unlink()
                            removed_files += 1
                        except OSError:
                            pass
            if ids_to_delete:
                cur.executemany("DELETE FROM sizes WHERE idtexture = ?", ids_to_delete)
                cur.executemany("DELETE FROM texture WHERE id = ?", ids_to_delete)
                conn.commit()
            conn.close()
        except sqlite3.Error as exc:
            logger.write_wizlog(cfg, f"Błąd czyszczenia Textures DB: {exc}", "ERROR")

    # Dodatkowo usuwamy bardzo stare osierocone pliki bezpośrednio po mtime
    if cfg.thumbnails_dir.exists():
        for thumb in cfg.thumbnails_dir.rglob("*"):
            if thumb.is_file():
                try:
                    if thumb.stat().st_mtime < cutoff_ts:
                        removed_bytes += thumb.stat().st_size
                        thumb.unlink()
                        removed_files += 1
                except OSError:
                    pass

    logger.write_wizlog(cfg, f"Stare miniatury (> {days} dni): {removed_files} plików, {format_size(removed_bytes)}")
    if not silent:
        logger.notify(
            cfg.addon_name,
            f"Usunięto {removed_files} miniatur ({format_size(removed_bytes)})",
        )
    return (removed_files, removed_bytes)


def purge_databases(cfg: Config) -> None:
    """Kompaktuje (VACUUM) najnowsze bazy danych SQLite Kodi 21."""
    dbs = find_latest_dbs(cfg.database_dir)
    if not dbs:
        xbmcgui.Dialog().ok(cfg.addon_name, "Nie znaleziono baz danych w folderze Database.")
        return
    compacted = []
    errors = []
    for name, db_path in sorted(dbs.items()):
        before = db_path.stat().st_size
        try:
            conn = sqlite3.connect(str(db_path), timeout=5.0)
            conn.execute("VACUUM")
            conn.close()
            after = db_path.stat().st_size
            saved = max(0, before - after)
            compacted.append(f"{db_path.name}: {format_size(before)} -> {format_size(after)} (-{format_size(saved)})")
        except sqlite3.Error as exc:
            errors.append(f"{db_path.name}: {exc}")

    report = "Skompaktowane bazy:\n" + "\n".join(compacted)
    if errors:
        report += "\n\nPominięte (zablokowane przez Kodi):\n" + "\n".join(errors)
    xbmcgui.Dialog().textviewer("Kompaktowanie baz danych", report)


def fresh_start(cfg: Config, confirm: bool = True, preserve_savedata: bool = True) -> bool:
    """Resetuje Kodi do czystego stanu z zachowaniem Wizarda, własnego Repo i opcjonalnie Save Data."""
    if confirm:
        ok = xbmcgui.Dialog().yesno(
            cfg.addon_name,
            "Czy na pewno chcesz wykonać [B]Fresh Start[/B]?\n"
            "Usunie to zainstalowane wtyczki, skórki i ustawienia Kodi "
            "(Twój Wizard i własne Repo zostaną zachowane).",
            yeslabel="Wykonaj Reset",
            nolabel="Anuluj",
        )
        if not ok:
            return False

    stash_dir = None
    if preserve_savedata:
        stash_dir = savedata.export_savedata_temp(cfg)

    protected_addons = {cfg.addon_id, "repository.mojekodi"} | DEFAULT_PROTECTED_ADDONS
    progress = xbmcgui.DialogProgress()
    progress.create(cfg.addon_name, "Czyszczenie dodatków i konfiguracji...")

    if cfg.addons_dir.exists():
        for entry in list(cfg.addons_dir.iterdir()):
            if entry.name in protected_addons or entry.name == "temp":
                continue
            try:
                if entry.is_dir():
                    shutil.rmtree(entry, ignore_errors=True)
                else:
                    entry.unlink(missing_ok=True)
            except OSError:
                pass

    progress.update(50, "Czyszczenie katalogu userdata...")
    keep_userdata = {"addon_data"}
    if cfg.userdata.exists():
        for entry in list(cfg.userdata.iterdir()):
            if entry.name in keep_userdata:
                continue
            try:
                if entry.is_dir():
                    shutil.rmtree(entry, ignore_errors=True)
                else:
                    entry.unlink(missing_ok=True)
            except OSError:
                pass

        if cfg.addon_data_dir.exists():
            for entry in list(cfg.addon_data_dir.iterdir()):
                if entry.name == cfg.addon_id:
                    continue
                try:
                    shutil.rmtree(entry, ignore_errors=True)
                except OSError:
                    pass

    if stash_dir:
        progress.update(80, "Przywracanie chronionych danych (Save Data)...")
        savedata.restore_savedata_temp(cfg, stash_dir)

    cfg.set_setting("installed_build_name", "")
    cfg.set_setting("installed_build_version", "")
    progress.update(100, "Zakończono Fresh Start!")
    progress.close()

    xbmcgui.Dialog().ok(
        cfg.addon_name,
        "Fresh Start został zakończony.\nUruchom ponownie Kodi (zamknij aplikację), aby wczytać czystą konfigurację.",
    )
    return True


def toggle_addons_dialog(cfg: Config) -> None:
    """Pozwala włączać lub wyłączać wtyczki przez JSON-RPC."""
    addons = kodi_rpc.get_addons()
    if not addons:
        xbmcgui.Dialog().ok(cfg.addon_name, "Nie udało się pobrać listy wtyczek przez JSON-RPC.")
        return

    addons = sorted(addons, key=lambda a: (a.get("name") or a.get("addonid", "")).lower())
    labels = []
    for item in addons:
        status = "[COLOR springgreen][WŁ][/COLOR]" if item.get("enabled") else "[COLOR tomato][WYŁ][/COLOR]"
        labels.append(f"{status} {item.get('name', item['addonid'])} ({item['addonid']})")

    idx = xbmcgui.Dialog().select("Włącz / Wyłącz wtyczkę", labels)
    if idx < 0:
        return
    chosen = addons[idx]
    target_state = not bool(chosen.get("enabled"))
    if kodi_rpc.set_addon_enabled(chosen["addonid"], target_state):
        stan = "włączono" if target_state else "wyłączono"
        logger.notify(cfg.addon_name, f"{chosen.get('name', chosen['addonid'])}: {stan}")
    else:
        logger.notify(cfg.addon_name, "Błąd zmiany stanu wtyczki.", xbmcgui.NOTIFICATION_ERROR)


def remove_addon_data_dialog(cfg: Config) -> None:
    """Usuwa folder danych wybranej wtyczki z userdata/addon_data."""
    if not cfg.addon_data_dir.exists():
        return
    dirs = sorted([d for d in cfg.addon_data_dir.iterdir() if d.is_dir() and d.name != cfg.addon_id], key=lambda p: p.name.lower())
    if not dirs:
        xbmcgui.Dialog().ok(cfg.addon_name, "Brak folderów danych wtyczek do usunięcia.")
        return
    labels = [f"{d.name} ({format_size(dir_size(d))})" for d in dirs]
    idx = xbmcgui.Dialog().select("Usuń dane wtyczki (addon_data)", labels)
    if idx < 0:
        return
    target = dirs[idx]
    if xbmcgui.Dialog().yesno(cfg.addon_name, f"Usunąć wszystkie zapisane dane dla:\n[B]{target.name}[/B]?"):
        shutil.rmtree(target, ignore_errors=True)
        logger.notify(cfg.addon_name, f"Usunięto dane: {target.name}")


def remove_addon_dialog(cfg: Config) -> None:
    """Odinstalowuje ręcznie folder wybranej wtyczki z addons/."""
    if not cfg.addons_dir.exists():
        return
    protected = {cfg.addon_id, "repository.mojekodi", "packages", "temp"}
    dirs = sorted([d for d in cfg.addons_dir.iterdir() if d.is_dir() and d.name not in protected], key=lambda p: p.name.lower())
    if not dirs:
        xbmcgui.Dialog().ok(cfg.addon_name, "Brak dodatków użytkownika do usunięcia.")
        return
    idx = xbmcgui.Dialog().select("Usuń dodatek", [d.name for d in dirs])
    if idx < 0:
        return
    target = dirs[idx]
    if xbmcgui.Dialog().yesno(cfg.addon_name, f"Usunąć wtyczkę [B]{target.name}[/B]?"):
        shutil.rmtree(target, ignore_errors=True)
        xbmc.executebuiltin("UpdateLocalAddons")
        logger.notify(cfg.addon_name, f"Usunięto wtyczkę: {target.name}")


def force_refresh_repos(cfg: Config) -> None:
    xbmc.executebuiltin("UpdateAddonRepos")
    logger.notify(cfg.addon_name, "Wymuszono odświeżenie repozytoriów.")


def force_update_addons(cfg: Config) -> None:
    xbmc.executebuiltin("UpdateLocalAddons")
    xbmc.executebuiltin("UpdateAddonRepos")
    logger.notify(cfg.addon_name, "Sprawdzanie aktualizacji wtyczek...")


def run_autoclean_if_due(cfg: Config) -> None:
    """Uruchamia automatyczne czyszczenie przy starcie Kodi zgodnie z harmonogramem."""
    if not cfg.get_bool("autoclean_enabled"):
        return

    freq_days = {0: 0, 1: 1, 2: 3, 3: 7}
    try:
        freq_idx = int(cfg.get_setting("autoclean_freq") or "2")
    except ValueError:
        freq_idx = 2
    interval_sec = freq_days.get(freq_idx, 3) * 86400

    try:
        last_run = float(cfg.get_setting("autoclean_last_run") or "0")
    except ValueError:
        last_run = 0.0

    now = time.time()
    if interval_sec > 0 and (now - last_run) < interval_sec:
        return

    freed = 0
    if cfg.get_bool("autoclean_cache"):
        freed += clear_cache(cfg, silent=True)
    if cfg.get_bool("autoclean_packages"):
        freed += clear_packages(cfg, silent=True)
    if cfg.get_bool("autoclean_thumbs"):
        _, thumb_bytes = clear_old_thumbnails(cfg, silent=True)
        freed += thumb_bytes

    cfg.set_setting("autoclean_last_run", str(int(now)))
    if freed > 0:
        logger.notify(cfg.addon_name, f"Auto-czyszczenie zwolniło {format_size(freed)}")
