# -*- coding: utf-8 -*-
"""Kopie zapasowe Kodi, przywracanie oraz eksport własnego Builda (.zip)."""

from datetime import datetime
from pathlib import Path
import zipfile
import xbmcgui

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


def create_backup(cfg: Config, mode: str = "full") -> Path | None:
    """Tworzy kopię zapasową ('full', 'userdata' lub 'build_export')."""
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    if mode == "userdata":
        zip_name = f"kodi_userdata_{stamp}.zip"
        include_addons = False
        skip_private = False
        title = "Kopia ustawień (Userdata)"
    elif mode == "build_export":
        strip_private = xbmcgui.Dialog().yesno(
            cfg.addon_name,
            "Tworzenie paczki Builda do publikacji (np. na GitHub Releases).\n"
            "Czy pominąć prywatne dane (hasła, sources.xml, chronione addon_data)?",
            yeslabel="Pomiń prywatne (zalecane)",
            nolabel="Dołącz wszystko",
        )
        zip_name = f"moj_build_kodi21_{stamp}.zip"
        include_addons = True
        skip_private = bool(strip_private)
        title = "Eksport własnego Builda"
    else:
        zip_name = f"kodi_full_backup_{stamp}.zip"
        include_addons = True
        skip_private = False
        title = "Pełna kopia Kodi"

    dest_zip = cfg.backup_dir / zip_name
    files = _collect_files(
        cfg,
        include_addons=include_addons,
        skip_databases=(mode == "build_export"),
        skip_private=skip_private,
    )
    if not files:
        xbmcgui.Dialog().ok(cfg.addon_name, "Brak plików do zarchiwizowania.")
        return None

    progress = xbmcgui.DialogProgress()
    progress.create(title, f"Przygotowanie {len(files)} plików...")
    total = len(files)

    try:
        with zipfile.ZipFile(dest_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for idx, (src, arcname) in enumerate(files, start=1):
                if progress.iscanceled():
                    progress.close()
                    dest_zip.unlink(missing_ok=True)
                    return None
                if mode == "build_export" and src.suffix.lower() == ".xml":
                    try:
                        portable = make_text_portable(src.read_text(encoding="utf-8", errors="replace"), cfg)
                        zf.writestr(arcname, portable.encode("utf-8"))
                    except OSError:
                        zf.write(src, arcname)
                else:
                    zf.write(src, arcname)
                if idx == 1 or idx % 20 == 0 or idx == total:
                    progress.update(int(idx * 100 / total), f"Pakowanie {idx}/{total}:\n{arcname[:70]}")
    except OSError as exc:
        progress.close()
        dest_zip.unlink(missing_ok=True)
        xbmcgui.Dialog().ok(title, f"Błąd tworzenia archiwum:\n{exc}")
        return None

    progress.close()
    size_str = format_size(dest_zip.stat().st_size)
    logger.write_wizlog(cfg, f"Utworzono archiwum {dest_zip} ({size_str})")
    xbmcgui.Dialog().ok(title, f"Gotowe!\nPlik: {dest_zip}\nRozmiar: {size_str}")
    return dest_zip


def list_backups(cfg: Config) -> list[Path]:
    if not cfg.backup_dir.exists():
        return []
    return sorted(cfg.backup_dir.glob("*.zip"), key=lambda p: p.stat().st_mtime, reverse=True)


def restore_backup_dialog(cfg: Config) -> bool:
    """Pozwala przywrócić wybraną kopię z katalogu kopii lub z dowolnej ścieżki."""
    backups = list_backups(cfg)
    choices = [f"{b.name} ({format_size(b.stat().st_size)})" for b in backups]
    choices.append("Wskaż inny plik ZIP...")

    idx = xbmcgui.Dialog().select("Przywróć kopię zapasową", choices)
    if idx < 0:
        return False

    if idx == len(backups):
        chosen = xbmcgui.Dialog().browse(1, "Wybierz plik kopii (.zip)", "files", ".zip")
        if not chosen:
            return False
        zip_path = Path(chosen)
    else:
        zip_path = backups[idx]

    if not xbmcgui.Dialog().yesno(
        cfg.addon_name,
        f"Przywrócić kopię [B]{zip_path.name}[/B]?\n"
        "Chronione dane (Save Data) zostaną automatycznie zachowane.",
    ):
        return False

    stash = savedata.export_savedata_temp(cfg)
    ok, count = extractor.extract_zip(
        zip_path,
        cfg.home,
        "Przywracanie kopii",
        excluded_prefixes=(f"addons/{cfg.addon_id}", "addons/repository.mojekodi"),
    )
    savedata.restore_savedata_temp(cfg, stash)

    if ok:
        xbmcgui.Dialog().ok(
            cfg.addon_name,
            f"Przywrócono {count} plików z kopii.\nUruchom ponownie Kodi, aby zastosować wszystkie zmiany.",
        )
    return ok


def delete_backup_dialog(cfg: Config) -> None:
    backups = list_backups(cfg)
    if not backups:
        xbmcgui.Dialog().ok(cfg.addon_name, "Brak zapisanych kopii zapasowych.")
        return
    labels = [f"{b.name} ({format_size(b.stat().st_size)})" for b in backups]
    idx = xbmcgui.Dialog().select("Usuń kopię zapasową", labels)
    if idx < 0:
        return
    target = backups[idx]
    if xbmcgui.Dialog().yesno(cfg.addon_name, f"Usunąć plik [B]{target.name}[/B]?"):
        target.unlink(missing_ok=True)
        logger.notify(cfg.addon_name, f"Usunięto kopię: {target.name}")
