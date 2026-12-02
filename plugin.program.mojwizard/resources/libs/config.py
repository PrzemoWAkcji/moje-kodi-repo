# -*- coding: utf-8 -*-
"""Centralna konfiguracja ścieżek i ustawień wtyczki dla Kodi 21 Omega."""

from __future__ import annotations

from pathlib import Path
import platform
import xbmc
import xbmcaddon
import xbmcvfs

import uservar


class Config:
    """Przechowuje metadane wtyczki, ścieżki Kodi oraz aktywne adresy manifestów."""

    def __init__(self):
        self.addon = xbmcaddon.Addon()
        self.addon_id = self.addon.getAddonInfo("id") or "plugin.program.mojwizard"
        self.addon_name = self.addon.getAddonInfo("name") or "Mój Wizard Kodi 21"
        self.addon_version = self.addon.getAddonInfo("version") or "1.0.0"
        self.addon_path = Path(xbmcvfs.translatePath(self.addon.getAddonInfo("path")))
        self.addon_data = Path(xbmcvfs.translatePath(self.addon.getAddonInfo("profile")))
        self.icon = self.addon.getAddonInfo("icon")
        self.fanart = self.addon.getAddonInfo("fanart")

        self.home = Path(xbmcvfs.translatePath("special://home"))
        self.addons_dir = Path(xbmcvfs.translatePath("special://home/addons"))
        self.packages_dir = self.addons_dir / "packages"
        self.userdata = Path(xbmcvfs.translatePath("special://userdata"))
        self.addon_data_dir = self.userdata / "addon_data"
        self.database_dir = Path(xbmcvfs.translatePath("special://database"))
        self.thumbnails_dir = Path(xbmcvfs.translatePath("special://thumbnails"))
        self.temp_dir = Path(xbmcvfs.translatePath("special://temp"))
        self.log_dir = Path(xbmcvfs.translatePath("special://logpath"))
        self.advanced_xml = self.userdata / "advancedsettings.xml"
        self.sources_xml = self.userdata / "sources.xml"
        self.favourites_xml = self.userdata / "favourites.xml"
        self.keymaps_dir = self.userdata / "keymaps"
        self.wizard_log = self.addon_data / "wizard.log"

        self.addon_data.mkdir(parents=True, exist_ok=True)

    @property
    def base_url(self) -> str:
        custom = (self.get_setting("custom_base_url") or "").strip().rstrip("/")
        return custom if custom else uservar.BASE_URL.rstrip("/")

    @property
    def builds_url(self) -> str:
        if self.get_setting("custom_base_url").strip():
            return f"{self.base_url}/manifests/builds.json"
        return uservar.BUILDS_MANIFEST_URL

    @property
    def addons_url(self) -> str:
        if self.get_setting("custom_base_url").strip():
            return f"{self.base_url}/manifests/addons.json"
        return uservar.ADDONS_MANIFEST_URL

    @property
    def apk_url(self) -> str:
        if self.get_setting("custom_base_url").strip():
            return f"{self.base_url}/manifests/apk.json"
        return uservar.APK_MANIFEST_URL

    @property
    def backup_location(self) -> str:
        raw = (self.get_setting("backup_path") or "special://home/backups/").strip()
        return raw if raw else "special://home/backups/"

    def is_remote_backup(self) -> bool:
        loc = self.backup_location.lower()
        return loc.startswith(("smb://", "nfs://", "ftp://", "sftp://", "dav://", "davs://"))

    @property
    def backup_dir(self) -> Path:
        raw = self.backup_location
        if self.is_remote_backup():
            # Lokalny folder roboczy do budowania paczek przed wysłaniem przez xbmcvfs
            path = self.temp_dir / "backup_staging"
        else:
            path = Path(xbmcvfs.translatePath(raw))
        path.mkdir(parents=True, exist_ok=True)
        return path

    def backup_retention_limit(self) -> int:
        """Zwraca maksymalną liczbę przechowywanych kopii zapasowych (0 = bez limitu)."""
        options = (0, 3, 5, 10)
        try:
            idx = int(self.get_setting("backup_retention") or "2")
            return options[idx]
        except (ValueError, IndexError):
            return 5

    def get_setting(self, key: str) -> str:
        return self.addon.getSetting(key)

    def get_bool(self, key: str) -> bool:
        return self.get_setting(key).lower() == "true"

    def set_setting(self, key: str, value) -> None:
        if isinstance(value, bool):
            self.addon.setSetting(key, "true" if value else "false")
        else:
            self.addon.setSetting(key, str(value))

    def saved_addon_ids(self) -> list[str]:
        raw = self.get_setting("saved_addons")
        return [item.strip() for item in raw.split(",") if item.strip()]

    def kodi_version_major(self) -> int:
        label = xbmc.getInfoLabel("System.BuildVersion") or "21.0"
        try:
            return int(label.split(".")[0])
        except ValueError:
            return 21

    def detect_platform(self) -> str:
        """Rozpoznaje platformę, na której działa Kodi (Android, Windows, Linux, macOS, Apple)."""
        checks = (
            ("System.Platform.Android", "android"),
            ("System.Platform.Windows", "windows"),
            ("System.Platform.OSX", "macos"),
            ("System.Platform.IOS", "ios"),
            ("System.Platform.TVOS", "tvos"),
            ("System.Platform.Linux", "linux"),
        )
        for cond, name in checks:
            if hasattr(xbmc, "getCondVisibility") and xbmc.getCondVisibility(cond):
                return name
        sys_name = platform.system().lower()
        if "windows" in sys_name:
            return "windows"
        if "darwin" in sys_name:
            return "macos"
        return "linux"

    def is_android(self) -> bool:
        return self.detect_platform() == "android"

    def downloads_dir(self) -> Path:
        """Zwraca odpowiedni folder Pobrane dla bieżącego systemu."""
        if self.is_android():
            android_dl = Path("/sdcard/Download")
            if android_dl.exists():
                return android_dl
        user_dl = Path.home() / "Downloads"
        if user_dl.exists():
            return user_dl
        fallback = self.home / "downloads"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback

    def colorize(self, text: str, color: str = uservar.COLOR_TEXT, bold: bool = False) -> str:
        out = f"[COLOR {color}]{text}[/COLOR]"
        return f"[B]{out}[/B]" if bold else out


def format_size(num_bytes: int) -> str:
    """Formatuje liczbę bajtów na czytelną jednostkę (B, KB, MB, GB)."""
    size = float(max(0, num_bytes))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024.0 or unit == "TB":
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024.0
    return f"{size:.1f} TB"
