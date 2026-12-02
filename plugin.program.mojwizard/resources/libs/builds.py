# -*- coding: utf-8 -*-
"""Zarządzanie własnymi buildami (nakładkami) Kodi 21 z manifestu builds.json."""

from __future__ import annotations

from pathlib import Path
import shutil
import xbmc
import xbmcgui

from resources.libs import downloader, extractor, kodi_rpc, logger, recipe, savedata
from resources.libs.config import Config


def parse_version(ver: str) -> tuple[int, ...]:
    """Konwertuje wersję typu '1.2.10' na krotkę liczb całkowitych do poprawnego porównania."""
    parts = []
    for chunk in str(ver or "0").replace("-", ".").split("."):
        digits = "".join(ch for ch in chunk if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts)


def is_newer_version(remote_ver: str, local_ver: str) -> bool:
    return parse_version(remote_ver) > parse_version(local_ver)


def fetch_builds(cfg: Config) -> list[dict]:
    data = downloader.fetch_json(cfg.builds_url)
    if not data:
        return []
    builds = data.get("builds", [])
    return builds if isinstance(builds, list) else []


def check_build_update_startup(cfg: Config) -> None:
    """Sprawdza przy starcie Kodi, czy jest dostępna nowa wersja zainstalowanego builda."""
    if not cfg.get_bool("auto_check_build"):
        return
    installed_name = cfg.get_setting("installed_build_name")
    installed_ver = cfg.get_setting("installed_build_version")
    if not installed_name:
        return
    for build in fetch_builds(cfg):
        if build.get("name") == installed_name:
            remote_ver = str(build.get("version", ""))
            if remote_ver and is_newer_version(remote_ver, installed_ver):
                logger.notify(
                    cfg.addon_name,
                    f"Dostępna aktualizacja builda {installed_name}: v{remote_ver}",
                    duration_ms=5000,
                )
            break


def _clean_for_fresh_install(cfg: Config) -> None:
    protected_addons = {cfg.addon_id, "repository.mojekodi", "repository.xbmc.org", "packages", "temp"}
    if cfg.addons_dir.exists():
        for item in list(cfg.addons_dir.iterdir()):
            if item.name in protected_addons:
                continue
            try:
                if item.is_dir():
                    shutil.rmtree(item, ignore_errors=True)
                else:
                    item.unlink(missing_ok=True)
            except OSError:
                pass
    if cfg.userdata.exists():
        # Zachowujemy Database (Addons33.db itp.) i guisettings.xml podczas pracy Kodi,
        # bo usunięcie otwartych baz SQLite w trakcie sesji powoduje SQLITE_MISUSE przy instalacji przepisu.
        # Thumbnails też zostaje: Kodi zapisuje tam okładki w trakcie działania, a skasowanie
        # katalogu zawiesza Kodi, gdy nowa skórka zaczyna pobierać obrazki.
        keep_userdata = {"addon_data", "Database", "guisettings.xml", "Thumbnails"}
        for item in list(cfg.userdata.iterdir()):
            if item.name in keep_userdata:
                continue
            try:
                if item.is_dir():
                    shutil.rmtree(item, ignore_errors=True)
                else:
                    item.unlink(missing_ok=True)
            except OSError:
                pass
        if cfg.addon_data_dir.exists():
            for item in list(cfg.addon_data_dir.iterdir()):
                if item.name != cfg.addon_id:
                    shutil.rmtree(item, ignore_errors=True)


def install_build_dialog(cfg: Config, build_id: str, fresh: bool = False) -> bool:
    """Pobiera i instaluje wybrany build z manifestu builds.json."""
    builds = fetch_builds(cfg)
    build = next((b for b in builds if str(b.get("id")) == str(build_id)), None)
    if not build:
        xbmcgui.Dialog().ok(cfg.addon_name, "Nie znaleziono wybranego builda w manifeście.")
        return False

    url = str(build.get("url", "")).strip()
    has_recipe = bool(build.get("addons") or build.get("repositories"))
    if "TWOJ_LOGIN" in url:
        url = ""
    if url and not url.startswith(("http://", "https://")):
        url = f"{cfg.base_url}/{url.lstrip('/')}"
    if not url and not has_recipe:
        xbmcgui.Dialog().ok(
            cfg.addon_name,
            "Build nie ma jeszcze skonfigurowanego poprawnego adresu URL paczki ZIP.\n"
            "Uzupełnij plik docs/manifests/builds.json w swoim repozytorium GitHub.",
        )
        return False

    name = str(build.get("name", build_id))
    version = str(build.get("version", "1.0.0"))
    mode_label = "Świeża instalacja (Fresh Install)" if fresh else "Instalacja / Aktualizacja"
    extra = ""
    if has_recipe:
        extra = (
            f"\nDodatki z repozytoriów autorów: {len(build.get('addons', []))}"
            " (Kodi może pytać o zgodę - potwierdzam automatycznie)."
        )
    if not xbmcgui.Dialog().yesno(
        cfg.addon_name,
        f"{mode_label} builda:\n[B]{name} v{version}[/B]\n\n"
        "Chronione dane (Save Data) zostaną zachowane." + extra,
    ):
        return False

    count = 0
    xbmc.log(f"[mojwizard] instalacja builda {build_id} (fresh={fresh}, przepis={has_recipe})", xbmc.LOGINFO)
    stash = savedata.export_savedata_temp(cfg)
    xbmc.log("[mojwizard] save data zabezpieczone", xbmc.LOGINFO)
    if fresh:
        _clean_for_fresh_install(cfg)

    if url:
        cfg.packages_dir.mkdir(parents=True, exist_ok=True)
        zip_dest = cfg.packages_dir / f"build_{build_id}_{version}.zip"
        ok_dl = downloader.download_file(
            url,
            zip_dest,
            title=f"Pobieranie: {name}",
            expected_sha256=str(build.get("sha256", "")),
        )
        if not ok_dl:
            savedata.restore_savedata_temp(cfg, stash)
            return False
        ok_ext, count = extractor.extract_zip(
            zip_dest,
            cfg.home,
            title=f"Instalacja builda: {name}",
            excluded_prefixes=(f"addons/{cfg.addon_id}", "addons/repository.mojekodi"),
        )
        zip_dest.unlink(missing_ok=True)
        if not ok_ext:
            savedata.restore_savedata_temp(cfg, stash)
            return False
        xbmc.executebuiltin("UpdateLocalAddons")

    savedata.restore_savedata_temp(cfg, stash)

    errors: list[str] = []
    skin_id = str(build.get("skin", "")).strip()
    if has_recipe:
        installed, errors = recipe.run_recipe(cfg, build)
        count += len(installed)
    elif skin_id:
        kodi_rpc.set_setting("lookandfeel.skin", skin_id)

    cfg.set_setting("installed_build_name", name)
    cfg.set_setting("installed_build_version", version)
    if errors:
        xbmcgui.Dialog().textviewer(
            f"{name} - uwagi z instalacji",
            "Nie wszystko się udało:\n\n" + "\n".join(f"- {e}" for e in errors)
            + "\n\nMożesz uruchomić instalację builda ponownie - zainstalowane elementy zostaną pominięte.",
        )

    logger.write_wizlog(cfg, f"Zainstalowano build {name} v{version} ({count} elementów)")

    if xbmcgui.Dialog().yesno(
        cfg.addon_name,
        f"Zainstalowano build [B]{name} v{version}[/B] ({count} elementów).\n"
        "Czy zamknąć teraz Kodi, aby poprawnie wczytać nową konfigurację?",
        yeslabel="Zamknij Kodi",
        nolabel="Później",
    ):
        xbmc.executebuiltin("Quit")
    return True
