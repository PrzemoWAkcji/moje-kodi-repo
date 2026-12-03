# -*- coding: utf-8 -*-
"""Główny punkt wejścia i menu wtyczki Mój Wizard Kodi 21."""

from __future__ import annotations

import sys
import xbmc
import xbmcgui

from resources.libs import (
    backup,
    builds,
    cache_settings,
    custom_repos,
    favourites,
    installer,
    keymaps,
    kodi_rpc,
    logger,
    maintenance,
    nettools,
    router,
    savedata,
)
from resources.libs.config import Config, format_size
import uservar


def show_main_menu(cfg: Config, menu: router.MenuHelper) -> None:
    installed_build = cfg.get_setting("installed_build_name")
    installed_ver = cfg.get_setting("installed_build_version")
    errors = logger.count_kodi_errors(cfg)

    header = f"{uservar.ADDON_TITLE} [v{cfg.addon_version}]"
    menu.add_item(header, {"mode": "sysinfo"})

    if installed_build:
        menu.add_item(
            f"[COLOR {uservar.COLOR_ACCENT}]Aktywny Build: {installed_build} (v{installed_ver})[/COLOR]",
            {"mode": "builds"},
            is_folder=True,
        )
    else:
        menu.add_item(
            f"[COLOR {uservar.COLOR_WARN}]Brak zainstalowanego builda — kliknij, aby wybrać[/COLOR]",
            {"mode": "builds"},
            is_folder=True,
        )

    menu.add_separator()
    menu.add_item("Buildy (Instalacja / Aktualizacja)", {"mode": "builds"}, is_folder=True)
    menu.add_item("Moje repozytoria i dodatki (własne)", {"mode": "custom_repos_menu"}, is_folder=True)
    menu.add_item("Konserwacja i Naprawa Kodi", {"mode": "maint"}, is_folder=True)
    menu.add_item("Buforowanie (Kodi 20/21) i Sieć", {"mode": "cache_menu"}, is_folder=True)
    menu.add_item("Kopie Zapasowe i Eksport Builda", {"mode": "backup_menu"}, is_folder=True)
    menu.add_item("Zapisz Dane (Save Data / Chronione Wtyczki)", {"mode": "savedata_menu"}, is_folder=True)
    menu.add_item("Instalator Dodatków i Skórek", {"mode": "addons_menu"}, is_folder=True)
    if cfg.is_android():
        menu.add_item("Instalator APK (Android)", {"mode": "apk_menu"}, is_folder=True)
    menu.add_separator()
    err_color = uservar.COLOR_ERROR if errors > 0 else uservar.COLOR_ACCENT
    menu.add_item(f"Błędy w kodi.log: [COLOR {err_color}]{errors}[/COLOR]", {"mode": "view_errors"})
    if errors > 0:
        menu.add_item("Pokaż ostatni błąd w kodi.log", {"mode": "view_last_error"})
    menu.add_item("Informacje o systemie i miejscu", {"mode": "sysinfo"})
    menu.add_item("Ustawienia Wizarda", {"mode": "settings"})
    menu.finish()


def show_builds_menu(cfg: Config, menu: router.MenuHelper) -> None:
    items = builds.fetch_builds(cfg)
    if not items:
        menu.add_item(
            f"[COLOR {uservar.COLOR_WARN}]Brak buildów w manifeście (sprawdź URL / połączenie)[/COLOR]",
            {"mode": "settings"},
        )
        menu.finish()
        return

    for b in items:
        bid = str(b.get("id", ""))
        name = str(b.get("name", bid))
        ver = str(b.get("version", "1.0.0"))
        kodi_target = str(b.get("kodi", "21"))
        desc = str(b.get("description", ""))
        icon = str(b.get("icon", "")) or cfg.icon
        fanart = str(b.get("fanart", "")) or cfg.fanart
        menu.add_item(
            f"[B]{name}[/B] [v{ver} | Kodi {kodi_target}]",
            {"mode": "view_build", "id": bid},
            is_folder=True,
            icon=icon,
            fanart=fanart,
            description=desc,
        )
    menu.finish()


def show_build_detail(cfg: Config, menu: router.MenuHelper, build_id: str) -> None:
    items = builds.fetch_builds(cfg)
    b = next((x for x in items if str(x.get("id")) == build_id), None)
    if not b:
        xbmcgui.Dialog().ok(cfg.addon_name, "Nie znaleziono wybranego builda.")
        return
    name = str(b.get("name", build_id))
    ver = str(b.get("version", "1.0.0"))
    desc = str(b.get("description", ""))
    icon = str(b.get("icon", "")) or cfg.icon
    fanart = str(b.get("fanart", "")) or cfg.fanart

    menu.add_item(f"[B]{name} v{ver}[/B]", {"mode": "noop"}, icon=icon, fanart=fanart, description=desc)
    if desc:
        menu.add_item(f"[COLOR silver]{desc}[/COLOR]", {"mode": "noop"}, icon=icon, fanart=fanart)
    menu.add_separator()
    menu.add_item(
        f"[COLOR {uservar.COLOR_ACCENT}][B]Świeża Instalacja (Fresh Install)[/B][/COLOR]",
        {"mode": "install_build", "id": build_id, "fresh": "1"},
        icon=icon,
        fanart=fanart,
    )
    menu.add_item(
        f"[COLOR {uservar.COLOR_PRIMARY}]Standardowa Instalacja / Aktualizacja[/COLOR]",
        {"mode": "install_build", "id": build_id, "fresh": "0"},
        icon=icon,
        fanart=fanart,
    )
    menu.finish()


def show_maint_menu(cfg: Config, menu: router.MenuHelper) -> None:
    cache_sz = format_size(maintenance.dir_size(cfg.temp_dir))
    pkg_sz = format_size(maintenance.dir_size(cfg.packages_dir))
    thumb_sz = format_size(maintenance.dir_size(cfg.thumbnails_dir))
    wizlog_sz = format_size(cfg.wizard_log.stat().st_size if cfg.wizard_log.exists() else 0)

    menu.add_item(f"Wyczyść Cache (temp): [COLOR springgreen]{cache_sz}[/COLOR]", {"mode": "clear_cache"})
    menu.add_item(f"Wyczyść Pakiety (.zip): [COLOR springgreen]{pkg_sz}[/COLOR]", {"mode": "clear_packages"})
    menu.add_item(f"Wyczyść Stare Miniatury (obecnie {thumb_sz})", {"mode": "clear_thumbs"})
    menu.add_item("Kompaktuj Bazy Danych (Purge / VACUUM)", {"mode": "purge_db"})
    menu.add_item("Wyczyść Stare Logi / Crashlogi", {"mode": "clear_crash"})
    menu.add_item("[COLOR tomato]Fresh Start (Reset Kodi)[/COLOR]", {"mode": "fresh_start"})
    menu.add_separator()
    menu.add_item("Włącz / Wyłącz wtyczki (JSON-RPC)", {"mode": "toggle_addons"})
    menu.add_item("Usuń wybraną wtyczkę", {"mode": "remove_addon"})
    menu.add_item("Usuń dane wtyczki (addon_data)", {"mode": "remove_addon_data"})
    menu.add_item("Wymuś odświeżenie wszystkich repozytoriów", {"mode": "refresh_repos"})
    menu.add_item("Wymuś aktualizację wtyczek", {"mode": "update_addons"})
    menu.add_separator()
    menu.add_item("SpeedTest (Cloudflare HTTP)", {"mode": "speedtest"})
    menu.add_item("Skaner repozytoriów (sprawdź martwe adresy)", {"mode": "scan_repos"})
    menu.add_item("Skaner źródeł (sources.xml)", {"mode": "scan_sources"})
    menu.add_item("Zarządzaj Ulubionymi (kolejność / nazwy w favourites.xml)", {"mode": "manage_favourites"})
    menu.add_item("Szablony mapowania pilota i klawiatury (keymaps)", {"mode": "keymap_presets"})
    menu.add_item("Konwertuj ścieżki na special:// (przenośność między urządzeniami)", {"mode": "convert_special"})
    menu.add_item("Przełącz Nieznane źródła (Unknown Sources)", {"mode": "toggle_unknown"})
    menu.add_item("Tryb aktualizacji wtyczek w Kodi", {"mode": "toggle_updates_mode"})
    menu.add_separator()
    menu.add_item("Przełącz Debug Log Kodi", {"mode": "toggle_debug"})
    menu.add_item("Szukaj frazy w kodi.log", {"mode": "search_kodi_log"})
    menu.add_item("Wyślij kodi.log na paste.kodi.tv (z maskowaniem haseł)", {"mode": "upload_kodi_log"})
    menu.add_item("Wyślij log sprzed awarii (kodi.old.log) na paste.kodi.tv", {"mode": "upload_kodi_old_log"})
    menu.add_item("Podgląd pełnego kodi.log", {"mode": "view_kodi_log"})
    menu.add_item(f"Podgląd loga Wizarda ({wizlog_sz})", {"mode": "view_wiz_log"})
    menu.add_item("Wyczyść log Wizarda", {"mode": "clear_wiz_log"})
    menu.finish()


def show_cache_menu(cfg: Config, menu: router.MenuHelper) -> None:
    fc = cache_settings.get_current_filecache()
    rf_val = fc.get("readfactor")
    rf_label = "Adaptacyjny" if rf_val == 0 else (f"{rf_val / 100:.2f}x" if isinstance(rf_val, int) else "?")

    menu.add_item(
        f"[COLOR {uservar.COLOR_ACCENT}][B]Zastosuj gotowy profil buforowania pod urządzenie[/B][/COLOR]",
        {"mode": "cache_preset"},
    )
    menu.add_separator()
    menu.add_item(f"Tryb buforowania (buffermode): [COLOR deepskyblue]{fc.get('buffermode')}[/COLOR]", {"mode": "cache_edit", "param": "buffermode"})
    menu.add_item(f"Pamięć bufora (memorysize): [COLOR deepskyblue]{fc.get('memorysize')} MB[/COLOR]", {"mode": "cache_edit", "param": "memorysize"})
    menu.add_item(f"Współczynnik odczytu (readfactor): [COLOR deepskyblue]{rf_label}[/COLOR]", {"mode": "cache_edit", "param": "readfactor"})
    menu.add_item(f"Rozmiar porcji (chunksize): [COLOR deepskyblue]{fc.get('chunksize')} B[/COLOR]", {"mode": "cache_edit", "param": "chunksize"})
    menu.add_separator()
    menu.add_item("Limity sieciowe (advancedsettings.xml)", {"mode": "adv_network"})
    if cache_settings.has_deprecated_cache_tag(cfg):
        menu.add_item("[COLOR gold]Usuń przestarzały tag <cache> z advancedsettings.xml[/COLOR]", {"mode": "adv_clean_cache"})
    menu.add_item("Podgląd advancedsettings.xml", {"mode": "adv_view"})
    menu.add_item("Usuń advancedsettings.xml", {"mode": "adv_remove"})
    menu.finish()


def show_backup_menu(cfg: Config, menu: router.MenuHelper) -> None:
    limit = cfg.backup_retention_limit()
    limit_str = "bez limitu" if limit == 0 else f"ostatnie {limit}"
    menu.add_item(
        f"[COLOR silver]Cel kopii: {cfg.backup_location} (rotacja: {limit_str})[/COLOR]",
        {"mode": "settings"},
    )
    menu.add_separator()
    menu.add_item(
        f"[COLOR {uservar.COLOR_ACCENT}][B]Eksportuj konfigurację jako własny Build (.zip)[/B][/COLOR]",
        {"mode": "backup_create", "bmode": "build_export"},
    )
    menu.add_item("Utwórz pełną kopię zapasową (Addons + Userdata)", {"mode": "backup_create", "bmode": "full"})
    menu.add_item("Utwórz kopię ustawień (tylko Userdata)", {"mode": "backup_create", "bmode": "userdata"})
    menu.add_separator()
    menu.add_item("Przywróć kopię zapasową (.zip)", {"mode": "backup_restore"})
    menu.add_item("Usuń zapisaną kopię zapasową", {"mode": "backup_delete"})
    menu.finish()


def show_savedata_menu(cfg: Config, menu: router.MenuHelper) -> None:
    count = len(cfg.saved_addon_ids())
    menu.add_item(f"Wybierz chronione wtyczki (obecnie: {count})", {"mode": "savedata_select"})
    menu.add_item("Zapisz paczkę Save Data na dysk (.zip)", {"mode": "savedata_export"})
    menu.add_item("Przywróć paczkę Save Data z dysku (.zip)", {"mode": "savedata_import"})
    menu.add_separator()
    menu.add_item("Konfiguruj w ustawieniach Wizarda", {"mode": "settings"})
    menu.finish()


def show_addons_menu(cfg: Config, menu: router.MenuHelper) -> None:
    items = installer.fetch_addons_manifest(cfg)
    if not items:
        menu.add_item("Brak dodatków w manifeście docs/manifests/addons.json", {"mode": "noop"})
        menu.finish()
        return
    for item in items:
        aid = str(item.get("id", ""))
        name = str(item.get("name", aid))
        cat = str(item.get("category", "Dodatek"))
        desc = str(item.get("description", ""))
        menu.add_item(f"[{cat}] {name}", {"mode": "install_addon", "id": aid}, description=desc)
    menu.finish()


def show_custom_repos_menu(cfg: Config, menu: router.MenuHelper) -> None:
    repos = custom_repos.get_custom_repo_urls(cfg)
    addons = custom_repos.get_custom_addon_ids(cfg)

    menu.add_item(
        f"[COLOR {uservar.COLOR_ACCENT}][B]+ Dodaj własne repozytorium (URL pliku ZIP)[/B][/COLOR]",
        {"mode": "custom_add_repo"},
    )
    menu.add_item(
        f"[COLOR {uservar.COLOR_ACCENT}][B]+ Dodaj własny dodatek (ID wtyczki)[/B][/COLOR]",
        {"mode": "custom_add_addon"},
    )
    menu.add_item("Zainstaluj zapisane repozytoria i dodatki teraz", {"mode": "custom_install_now"})
    menu.add_item("Usuń pozycję z listy", {"mode": "custom_remove_item"})
    menu.add_separator()
    if not repos and not addons:
        menu.add_item("[COLOR silver]Brak własnych wpisów — dodaj powyżej (zostaną po resecie)[/COLOR]", {"mode": "noop"})
    for url in repos:
        menu.add_item(f"[Repo ZIP] {url}", {"mode": "noop"})
    for aid in addons:
        menu.add_item(f"[Dodatek] {aid}", {"mode": "noop"})
    menu.finish()


def show_apk_menu(cfg: Config, menu: router.MenuHelper) -> None:
    items = installer.fetch_apk_manifest(cfg)
    if not items:
        menu.add_item("Brak plików APK w manifeście docs/manifests/apk.json", {"mode": "noop"})
        menu.finish()
        return
    for item in items:
        aid = str(item.get("id", ""))
        name = str(item.get("name", aid))
        ver = str(item.get("version", ""))
        menu.add_item(f"{name} {ver}".strip(), {"mode": "install_apk", "id": aid})
    menu.finish()


def dispatch(argv: list[str] | None = None) -> None:
    args = argv if argv is not None else sys.argv
    plugin_url = args[0]
    handle = int(args[1]) if len(args) > 1 else -1
    params = router.parse_params(args[2] if len(args) > 2 else "")

    cfg = Config()
    menu = router.MenuHelper(plugin_url, handle, default_icon=cfg.icon, default_fanart=cfg.fanart)
    mode = params.get("mode", "")

    folder_views = {
        "": lambda: show_main_menu(cfg, menu),
        "builds": lambda: show_builds_menu(cfg, menu),
        "view_build": lambda: show_build_detail(cfg, menu, params.get("id", "")),
        "custom_repos_menu": lambda: show_custom_repos_menu(cfg, menu),
        "maint": lambda: show_maint_menu(cfg, menu),
        "cache_menu": lambda: show_cache_menu(cfg, menu),
        "backup_menu": lambda: show_backup_menu(cfg, menu),
        "savedata_menu": lambda: show_savedata_menu(cfg, menu),
        "addons_menu": lambda: show_addons_menu(cfg, menu),
        "apk_menu": lambda: show_apk_menu(cfg, menu),
    }
    if mode in folder_views:
        folder_views[mode]()
        return

    actions = {
        "noop": lambda: None,
        "settings": lambda: cfg.addon.openSettings(),
        "install_build": lambda: builds.install_build_dialog(cfg, params.get("id", ""), fresh=params.get("fresh") == "1"),
        "clear_cache": lambda: (maintenance.clear_cache(cfg), xbmc.executebuiltin("Container.Refresh")),
        "clear_packages": lambda: (maintenance.clear_packages(cfg), xbmc.executebuiltin("Container.Refresh")),
        "clear_thumbs": lambda: (maintenance.clear_old_thumbnails(cfg), xbmc.executebuiltin("Container.Refresh")),
        "purge_db": lambda: maintenance.purge_databases(cfg),
        "clear_crash": lambda: maintenance.clear_crash_logs(cfg),
        "fresh_start": lambda: maintenance.fresh_start(cfg),
        "toggle_addons": lambda: maintenance.toggle_addons_dialog(cfg),
        "remove_addon": lambda: maintenance.remove_addon_dialog(cfg),
        "remove_addon_data": lambda: maintenance.remove_addon_data_dialog(cfg),
        "refresh_repos": lambda: maintenance.force_refresh_repos(cfg),
        "update_addons": lambda: maintenance.force_update_addons(cfg),
        "cache_preset": lambda: (cache_settings.apply_preset_dialog(cfg), xbmc.executebuiltin("Container.Refresh")),
        "cache_edit": lambda: (cache_settings.edit_single_filecache_param(cfg, params.get("param", "")), xbmc.executebuiltin("Container.Refresh")),
        "adv_network": lambda: cache_settings.configure_network_timeouts(cfg),
        "adv_clean_cache": lambda: (cache_settings.remove_deprecated_cache_tag(cfg), xbmc.executebuiltin("Container.Refresh")),
        "adv_view": lambda: cache_settings.view_advanced_xml(cfg),
        "adv_remove": lambda: cache_settings.remove_advanced_xml(cfg),
        "backup_create": lambda: backup.create_backup(cfg, mode=params.get("bmode", "full")),
        "backup_restore": lambda: backup.restore_backup_dialog(cfg),
        "backup_delete": lambda: backup.delete_backup_dialog(cfg),
        "convert_special": lambda: backup.convert_paths_to_special_dialog(cfg),
        "manage_favourites": lambda: favourites.manage_favourites_dialog(cfg),
        "keymap_presets": lambda: keymaps.apply_keymap_preset_dialog(cfg),
        "search_kodi_log": lambda: logger.search_kodi_log_dialog(cfg),
        "upload_kodi_log": lambda: logger.upload_log_to_paste(cfg),
        "upload_kodi_old_log": lambda: logger.upload_log_to_paste(cfg, previous=True),
        "savedata_select": lambda: savedata.manage_saved_addons_dialog(cfg),
        "savedata_export": lambda: savedata.export_savedata_zip(cfg),
        "savedata_import": lambda: savedata.import_savedata_zip(cfg),
        "install_addon": lambda: installer.install_addon_from_manifest(cfg, params.get("id", "")),
        "install_apk": lambda: installer.install_apk_from_manifest(cfg, params.get("id", "")),
        "custom_add_repo": lambda: (custom_repos.add_custom_repo_dialog(cfg), xbmc.executebuiltin("Container.Refresh")),
        "custom_add_addon": lambda: (custom_repos.add_custom_addon_dialog(cfg), xbmc.executebuiltin("Container.Refresh")),
        "custom_remove_item": lambda: (custom_repos.remove_custom_item_dialog(cfg), xbmc.executebuiltin("Container.Refresh")),
        "custom_install_now": lambda: custom_repos.install_custom_now(cfg),
        "speedtest": lambda: nettools.run_speedtest(cfg),
        "scan_repos": lambda: nettools.scan_repositories(cfg),
        "scan_sources": lambda: nettools.scan_sources(cfg),
        "sysinfo": lambda: nettools.show_system_info(cfg),
        "toggle_unknown": lambda: nettools.toggle_unknown_sources(cfg),
        "toggle_updates_mode": lambda: nettools.toggle_addon_updates_mode(cfg),
        "toggle_debug": lambda: logger.toggle_debug(cfg),
        "view_errors": lambda: logger.view_errors(cfg, last_only=False),
        "view_last_error": lambda: logger.view_errors(cfg, last_only=True),
        "view_kodi_log": lambda: logger.view_file("kodi.log", logger.find_kodi_log(cfg)),
        "view_wiz_log": lambda: logger.view_file("wizard.log", cfg.wizard_log),
        "clear_wiz_log": lambda: (logger.clear_wizard_log(cfg), xbmc.executebuiltin("Container.Refresh")),
    }
    handler = actions.get(mode)
    if handler:
        handler()
    else:
        logger.notify(cfg.addon_name, f"Nieznana akcja: {mode}", xbmcgui.NOTIFICATION_WARNING)


if __name__ == "__main__":
    dispatch()
