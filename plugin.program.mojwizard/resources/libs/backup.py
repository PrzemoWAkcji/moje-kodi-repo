# -*- coding: utf-8 -*-
"""Kopie zapasowe (lokalne oraz SMB/NFS), rotacja archiwów i przenośny eksport Builda."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import time
import zipfile
import xbmcgui
import xbmcvfs

from resources.libs import extractor, logger, savedata
from resources.libs.config import Config, format_size

EXCLUDED_DIRS = {"packages", "temp", "Thumbnails", "__pycache__", "backups"}
EXCLUDED_FILES = {"kodi.log", "kodi.old.log", "xbmc.log", "xbmc.old.log"}


def make_text_portable(text: str, cfg: Config) -> str:
    """Zamienia bezwzględne ścieżki bieżącego urządzenia na przenośne special://home/ i special://userdata/."""
    replacements: list[tuple[str, str]] = []
    for base_path, special_prefix in (
        (cfg.userdata, "special://userdata"),
        (cfg.home, "special://home"),
    ):
        raw_str = str(base_path).rstrip("/\\")
        posix_str = base_path.as_posix().rstrip("/")
        win_str = raw_str.replace("/", "\\")
        for candidate in {raw_str, posix_str, win_str}:
            if candidate:
                replacements.append((candidate + "/", special_prefix + "/"))
                replacements.append((candidate + "\\", special_prefix + "/"))
                replacements.append((candidate, special_prefix))

    # Najdłuższe dopasowania najpierw (userdata przed home)
    replacements.sort(key=lambda pair: len(pair[0]), reverse=True)
    out = text
    for old, new in replacements:
        if old in out:
            out = out.replace(old, new)
    return out


def convert_paths_to_special_dialog(cfg: Config) -> int:
    """Konwertuje bezwzględne ścieżki w plikach XML w userdata/ na przenośne special://."""
    changed = 0
    if not cfg.userdata.exists():
        return 0
    for xml_file in cfg.userdata.rglob("*.xml"):
        if not xml_file.is_file():
            continue
        try:
            content = xml_file.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        converted = make_text_portable(content, cfg)
        if converted != content:
            try:
                xml_file.write_text(converted, encoding="utf-8")
                changed += 1
            except OSError:
                pass
    logger.notify(cfg.addon_name, f"Przekonwertowano ścieżki w {changed} plikach XML")
    return changed


def _should_skip(rel_parts: tuple[str, ...], skip_databases: bool, skip_private: bool, cfg: Config) -> bool:
    if any(part in EXCLUDED_DIRS for part in rel_parts):
        return True
    filename = rel_parts[-1]
    if filename in EXCLUDED_FILES or filename.endswith(".dmp"):
        return True
    if skip_databases and len(rel_parts) >= 2 and rel_parts[0] == "userdata" and rel_parts[1] == "Database":
        if filename.startswith("Textures"):
            return True
    if skip_private and len(rel_parts) >= 2 and rel_parts[0] == "userdata":
        if filename in {"passwords.xml", "sources.xml", "favourites.xml"}:
            return True
        if len(rel_parts) >= 3 and rel_parts[1] == "addon_data":
            if rel_parts[2] == cfg.addon_id or rel_parts[2] in set(cfg.saved_addon_ids()):
                return True
    return False


def _collect_files(cfg: Config, include_addons: bool, skip_databases: bool, skip_private: bool) -> list[tuple[Path, str]]:
    files: list[tuple[Path, str]] = []
    roots = ["userdata"] + (["addons"] if include_addons else [])
    for root_name in roots:
        root_dir = cfg.home / root_name
        if not root_dir.exists():
            continue
        for item in root_dir.rglob("*"):
            if not item.is_file():
                continue
            rel = item.relative_to(cfg.home)
            if _should_skip(rel.parts, skip_databases=skip_databases, skip_private=skip_private, cfg=cfg):
                continue
            files.append((item, rel.as_posix()))
    return files


def _remote_join(base_uri: str, filename: str) -> str:
    return f"{base_uri.rstrip('/')}/{filename}"


def enforce_backup_retention(cfg: Config) -> int:
    """Usuwa najstarsze archiwa kopii (kodi_full_backup_* / kodi_userdata_*) ponad limit."""
    limit = cfg.backup_retention_limit()
    if limit <= 0:
        return 0
    managed_prefixes = ("kodi_full_backup_", "kodi_userdata_", "kodi_auto_backup_")
    deleted = 0

    if cfg.is_remote_backup():
        try:
            _, files = xbmcvfs.listdir(cfg.backup_location)
        except Exception:
            return 0
        managed = sorted([f for f in files if f.startswith(managed_prefixes) and f.endswith(".zip")], reverse=True)
        for old_name in managed[limit:]:
            if xbmcvfs.delete(_remote_join(cfg.backup_location, old_name)):
                deleted += 1
        return deleted

    managed_paths = sorted(
        [p for p in cfg.backup_dir.glob("*.zip") if p.name.startswith(managed_prefixes)],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for old_path in managed_paths[limit:]:
        old_path.unlink(missing_ok=True)
        deleted += 1
    return deleted


def create_backup(cfg: Config, mode: str = "full", silent: bool = False) -> Path | None:
    """Tworzy kopię zapasową ('full', 'userdata', 'auto' lub 'build_export') z obsługą SMB/NFS."""
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    if mode == "userdata":
        zip_name = f"kodi_userdata_{stamp}.zip"
        include_addons = False
        skip_private = False
        title = "Kopia ustawień (Userdata)"
    elif mode == "auto":
        zip_name = f"kodi_auto_backup_{stamp}.zip"
        include_addons = False
        skip_private = False
        title = "Automatyczna kopia ustawień"
    elif mode == "build_export":
        strip_private = True
        if not silent:
            strip_private = xbmcgui.Dialog().yesno(
                cfg.addon_name,
                "Tworzenie paczki Builda do publikacji (np. na GitHub Releases).\n"
                "Czy pominąć prywatne dane (hasła, sources.xml, chronione addon_data)?",
                yeslabel="Pomiń prywatne (zalecane)",
                nolabel="Dołącz wszystko",
            )
        zip_name = f"moj_build_kodi_{stamp}.zip"
        include_addons = True
        skip_private = bool(strip_private)
        title = "Eksport własnego Builda"
    else:
        zip_name = f"kodi_full_backup_{stamp}.zip"
        include_addons = True
        skip_private = False
        title = "Pełna kopia Kodi"

    local_zip = cfg.backup_dir / zip_name
    files = _collect_files(
        cfg,
        include_addons=include_addons,
        skip_databases=(mode == "build_export"),
        skip_private=skip_private,
    )
    if not files:
        if not silent:
            xbmcgui.Dialog().ok(cfg.addon_name, "Brak plików do zarchiwizowania.")
        return None

    progress = None if silent else xbmcgui.DialogProgress()
    if progress:
        progress.create(title, f"Przygotowanie {len(files)} plików...")
    total = len(files)
    convert_special = mode == "build_export" and cfg.get_bool("convert_special_on_export")

    try:
        with zipfile.ZipFile(local_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for idx, (src, arcname) in enumerate(files, start=1):
                if progress and progress.iscanceled():
                    progress.close()
                    local_zip.unlink(missing_ok=True)
                    return None
                if convert_special and src.suffix.lower() == ".xml":
                    try:
                        portable = make_text_portable(src.read_text(encoding="utf-8", errors="replace"), cfg)
                        zf.writestr(arcname, portable.encode("utf-8"))
                    except OSError:
                        zf.write(src, arcname)
                else:
                    zf.write(src, arcname)
                if progress and (idx == 1 or idx % 20 == 0 or idx == total):
                    progress.update(int(idx * 100 / total), f"Pakowanie {idx}/{total}:\n{arcname[:70]}")
    except OSError as exc:
        if progress:
            progress.close()
        local_zip.unlink(missing_ok=True)
        if not silent:
            xbmcgui.Dialog().ok(title, f"Błąd tworzenia archiwum:\n{exc}")
        return None

    if progress:
        progress.close()

    size_str = format_size(local_zip.stat().st_size)
    display_dest = str(local_zip)

    if cfg.is_remote_backup():
        remote_target = _remote_join(cfg.backup_location, zip_name)
        copied = xbmcvfs.copy(str(local_zip), remote_target)
        local_zip.unlink(missing_ok=True)
        if not copied:
            if not silent:
                xbmcgui.Dialog().ok(title, f"Nie udało się zapisać kopii na dysku sieciowym:\n{remote_target}")
            return None
        display_dest = remote_target

    if mode != "build_export":
        pruned = enforce_backup_retention(cfg)
        if pruned:
            logger.write_wizlog(cfg, f"Rotacja kopii: usunięto {pruned} najstarszych archiwów")

    logger.write_wizlog(cfg, f"Utworzono archiwum {display_dest} ({size_str})")
    if not silent:
        xbmcgui.Dialog().ok(title, f"Gotowe!\nPlik: {display_dest}\nRozmiar: {size_str}")
    return Path(display_dest) if not cfg.is_remote_backup() else local_zip


def list_backup_entries(cfg: Config) -> list[dict[str, str]]:
    """Zwraca listę dostępnych kopii (lokalnych lub z udziału SMB/NFS)."""
    if cfg.is_remote_backup():
        try:
            _, files = xbmcvfs.listdir(cfg.backup_location)
        except Exception:
            return []
        zips = sorted([f for f in files if f.lower().endswith(".zip")], reverse=True)
        return [{"name": f, "uri": _remote_join(cfg.backup_location, f), "label": f} for f in zips]

    if not cfg.backup_dir.exists():
        return []
    paths = sorted(cfg.backup_dir.glob("*.zip"), key=lambda p: p.stat().st_mtime, reverse=True)
    return [
        {"name": p.name, "uri": str(p), "label": f"{p.name} ({format_size(p.stat().st_size)})"}
        for p in paths
    ]


def restore_backup_dialog(cfg: Config) -> bool:
    """Pozwala przywrócić wybraną kopię (lokalną, z SMB/NFS lub wskazaną ręcznie)."""
    entries = list_backup_entries(cfg)
    choices = [e["label"] for e in entries]
    choices.append("Wskaż inny plik ZIP...")

    idx = xbmcgui.Dialog().select("Przywróć kopię zapasową", choices)
    if idx < 0:
        return False

    cleanup_tmp = False
    if idx == len(entries):
        chosen = xbmcgui.Dialog().browse(1, "Wybierz plik kopii (.zip)", "files", ".zip")
        if not chosen:
            return False
        selected_uri = chosen
        selected_name = Path(chosen).name
    else:
        selected_uri = entries[idx]["uri"]
        selected_name = entries[idx]["name"]

    if not xbmcgui.Dialog().yesno(
        cfg.addon_name,
        f"Przywrócić kopię [B]{selected_name}[/B]?\n"
        "Chronione dane (Save Data) zostaną automatycznie zachowane.",
    ):
        return False

    if selected_uri.lower().startswith(("smb://", "nfs://", "ftp://", "sftp://", "dav://", "davs://")):
        tmp_zip = cfg.temp_dir / f"restore_{selected_name}"
        if not xbmcvfs.copy(selected_uri, str(tmp_zip)):
            xbmcgui.Dialog().ok(cfg.addon_name, f"Nie udało się pobrać kopii z:\n{selected_uri}")
            return False
        zip_path = tmp_zip
        cleanup_tmp = True
    else:
        zip_path = Path(selected_uri)

    stash = savedata.export_savedata_temp(cfg)
    ok, count = extractor.extract_zip(
        zip_path,
        cfg.home,
        "Przywracanie kopii",
        excluded_prefixes=(f"addons/{cfg.addon_id}", "addons/repository.mojekodi"),
    )
    savedata.restore_savedata_temp(cfg, stash)
    if cleanup_tmp:
        zip_path.unlink(missing_ok=True)

    if ok:
        xbmcgui.Dialog().ok(
            cfg.addon_name,
            f"Przywrócono {count} plików z kopii.\nUruchom ponownie Kodi, aby zastosować wszystkie zmiany.",
        )
    return ok


def delete_backup_dialog(cfg: Config) -> None:
    entries = list_backup_entries(cfg)
    if not entries:
        xbmcgui.Dialog().ok(cfg.addon_name, "Brak zapisanych kopii zapasowych.")
        return
    idx = xbmcgui.Dialog().select("Usuń kopię zapasową", [e["label"] for e in entries])
    if idx < 0:
        return
    target = entries[idx]
    if xbmcgui.Dialog().yesno(cfg.addon_name, f"Usunąć plik [B]{target['name']}[/B]?"):
        if cfg.is_remote_backup():
            xbmcvfs.delete(target["uri"])
        else:
            Path(target["uri"]).unlink(missing_ok=True)
        logger.notify(cfg.addon_name, f"Usunięto kopię: {target['name']}")


def run_autobackup_if_due(cfg: Config) -> None:
    """Tworzy automatyczną kopię ustawień (Userdata) zgodnie z harmonogramem."""
    if not cfg.get_bool("autobackup_enabled"):
        return
    freq_days = {0: 7, 1: 14, 2: 30}
    try:
        idx = int(cfg.get_setting("autobackup_freq") or "0")
    except ValueError:
        idx = 0
    interval_sec = freq_days.get(idx, 7) * 86400

    try:
        last_run = float(cfg.get_setting("autobackup_last_run") or "0")
    except ValueError:
        last_run = 0.0

    now = time.time()
    if (now - last_run) < interval_sec:
        return

    res = create_backup(cfg, mode="auto", silent=True)
    if res is not None:
        cfg.set_setting("autobackup_last_run", str(int(now)))
        logger.notify(cfg.addon_name, "Wykonano automatyczną kopię ustawień")
