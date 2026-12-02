# -*- coding: utf-8 -*-
"""Konfiguracja buforowania Kodi 21 Omega (JSON-RPC filecache.*) oraz advancedsettings.xml."""

from __future__ import annotations

from xml.etree import ElementTree as ET

from resources.libs import xmlcompat
import xbmcgui

from resources.libs import kodi_rpc, logger
from resources.libs.config import Config

# Stałe zgodne z kodem źródłowym Kodi 21 Omega (xbmc/filesystem/IFileTypes.h & ServicesSettings.cpp)
BUFFER_MODES = [
    (4, "Wszystkie sieciowe (Internet + SMB/NFS — domyślny K21)"),
    (0, "Wszystkie internetowe (HTTP/HTTPS/FTP/WebDAV)"),
    (1, "Wszystkie systemy plików (w tym dyski lokalne)"),
    (2, "Tylko prawdziwe strumienie internetowe"),
    (3, "Brak buforowania (wyłączone)"),
]

MEMORY_SIZES_MB = [16, 20, 24, 32, 48, 64, 96, 128, 192, 256, 384, 512, 768, 1024, 0]

READ_FACTORS = [
    (0, "Adaptacyjny (zalecany dla Android TV w Kodi 21)"),
    (150, "1.5x"),
    (200, "2x"),
    (300, "3x"),
    (400, "4x (domyślny)"),
    (500, "5x"),
    (700, "7x"),
    (1000, "10x"),
    (1500, "15x"),
    (2000, "20x"),
]

CHUNK_SIZES = [
    (16384, "16 KB"),
    (32768, "32 KB"),
    (65536, "64 KB"),
    (131072, "128 KB (domyślny)"),
    (262144, "256 KB"),
    (524288, "512 KB"),
    (1048576, "1 MB"),
]

PRESETS = {
    "low_ram_2gb": {
        "name": "Urządzenie 1-2 GB RAM (Smart TV / Stick / TV Box)",
        "buffermode": 4,
        "memorysize": 64,
        "readfactor": 0,
        "chunksize": 131072,
    },
    "mid_ram_4gb": {
        "name": "Urządzenie 3-4 GB RAM (Box / Tablet / Raspberry Pi)",
        "buffermode": 4,
        "memorysize": 128,
        "readfactor": 0,
        "chunksize": 262144,
    },
    "high_ram_8gb": {
        "name": "Komputer PC / Mac / HTPC / Shield Pro (8 GB+ RAM)",
        "buffermode": 4,
        "memorysize": 256,
        "readfactor": 0,
        "chunksize": 262144,
    },
    "weak_wifi": {
        "name": "Słabe Wi-Fi / stabilny zapas (128 MB, 5x)",
        "buffermode": 4,
        "memorysize": 128,
        "readfactor": 500,
        "chunksize": 131072,
    },
    "kodi_default": {
        "name": "Domyślne ustawienia Kodi",
        "buffermode": 4,
        "memorysize": 20,
        "readfactor": 400,
        "chunksize": 131072,
    },
}


def get_current_filecache() -> dict[str, int | None]:
    """Odczytuje bieżące ustawienia bufora z Kodi 21."""
    return {
        "buffermode": kodi_rpc.get_setting("filecache.buffermode"),
        "memorysize": kodi_rpc.get_setting("filecache.memorysize"),
        "readfactor": kodi_rpc.get_setting("filecache.readfactor"),
        "chunksize": kodi_rpc.get_setting("filecache.chunksize"),
    }


def _apply_legacy_xml_cache(cfg: Config, buffermode: int, memorysize_mb: int, readfactor: int) -> bool:
    """Zapisuje klasyczny blok <cache> w advancedsettings.xml dla Kodi 19/20."""
    # Mapowanie trybów bufora na klasyczne wartości Kodi 19/20 (0=internet, 1=all, 2=true internet, 3=none)
    legacy_mode = 1 if buffermode in (1, 4) else buffermode
    bytes_val = int(memorysize_mb) * 1024 * 1024
    rf_float = 4.0 if readfactor == 0 else round(readfactor / 100.0, 2)

    root = _load_advanced_root(cfg)
    cache_el = root.find("./cache")
    if cache_el is None:
        cache_el = ET.SubElement(root, "cache")

    for tag, val in (("buffermode", legacy_mode), ("memorysize", bytes_val), ("readfactor", rf_float)):
        el = cache_el.find(tag)
        if el is None:
            el = ET.SubElement(cache_el, tag)
        el.text = str(val)

    _save_advanced_root(cfg, root)
    logger.write_wizlog(cfg, f"Zapisano <cache> w advancedsettings.xml dla Kodi {cfg.kodi_version_major()}")
    return True


def apply_filecache(cfg: Config, buffermode: int, memorysize: int, readfactor: int, chunksize: int) -> bool:
    """Zapisuje ustawienia buforowania zgodnie z wersją Kodi (21+ JSON-RPC, 19/20 XML)."""
    if cfg.kodi_version_major() < 21:
        return _apply_legacy_xml_cache(cfg, buffermode, memorysize, readfactor)

    ok = all(
        [
            kodi_rpc.set_setting("filecache.buffermode", int(buffermode)),
            kodi_rpc.set_setting("filecache.memorysize", int(memorysize)),
            kodi_rpc.set_setting("filecache.readfactor", int(readfactor)),
            kodi_rpc.set_setting("filecache.chunksize", int(chunksize)),
        ]
    )
    if ok:
        logger.write_wizlog(
            cfg,
            f"Zapisano filecache K21+: mode={buffermode}, mem={memorysize}MB, read={readfactor}, chunk={chunksize}",
        )
    return ok


def apply_preset_dialog(cfg: Config) -> None:
    keys = list(PRESETS.keys())
    labels = [PRESETS[k]["name"] for k in keys]
    idx = xbmcgui.Dialog().select("Wybierz profil buforowania pod urządzenie", labels)
    if idx < 0:
        return
    p = PRESETS[keys[idx]]
    if apply_filecache(cfg, p["buffermode"], p["memorysize"], p["readfactor"], p["chunksize"]):
        logger.notify(cfg.addon_name, f"Zastosowano profil: {p['name']}")
        if cfg.kodi_version_major() >= 21 and has_deprecated_cache_tag(cfg):
            if xbmcgui.Dialog().yesno(
                cfg.addon_name,
                "Wykryto przestarzały blok <cache> w pliku advancedsettings.xml.\n"
                "W Kodi 21 Omega jest on ignorowany i powoduje ostrzeżenia w logu.\n"
                "Czy usunąć przestarzały blok <cache>?",
            ):
                remove_deprecated_cache_tag(cfg)
    else:
        xbmcgui.Dialog().ok(
            cfg.addon_name,
            "Nie udało się zapisać ustawień buforowania.",
        )


def edit_single_filecache_param(cfg: Config, param: str) -> None:
    if param == "buffermode":
        idx = xbmcgui.Dialog().select("Tryb buforowania (filecache.buffermode)", [label for _, label in BUFFER_MODES])
        if idx >= 0 and kodi_rpc.set_setting("filecache.buffermode", BUFFER_MODES[idx][0]):
            logger.notify(cfg.addon_name, "Zaktualizowano Tryb buforowania")
    elif param == "memorysize":
        labels = ["0 MB (bufor na dysku zamiast RAM)" if m == 0 else f"{m} MB (zużywa ~{m * 3} MB RAM)" for m in MEMORY_SIZES_MB]
        idx = xbmcgui.Dialog().select("Rozmiar pamięci bufora (filecache.memorysize)", labels)
        if idx >= 0 and kodi_rpc.set_setting("filecache.memorysize", MEMORY_SIZES_MB[idx]):
            logger.notify(cfg.addon_name, f"Ustawiono pamięć bufora: {MEMORY_SIZES_MB[idx]} MB")
    elif param == "readfactor":
        idx = xbmcgui.Dialog().select("Współczynnik odczytu (filecache.readfactor)", [label for _, label in READ_FACTORS])
        if idx >= 0 and kodi_rpc.set_setting("filecache.readfactor", READ_FACTORS[idx][0]):
            logger.notify(cfg.addon_name, "Zaktualizowano Współczynnik odczytu")
    elif param == "chunksize":
        idx = xbmcgui.Dialog().select("Rozmiar porcji (filecache.chunksize)", [label for _, label in CHUNK_SIZES])
        if idx >= 0 and kodi_rpc.set_setting("filecache.chunksize", CHUNK_SIZES[idx][0]):
            logger.notify(cfg.addon_name, "Zaktualizowano Rozmiar porcji")


def _load_advanced_root(cfg: Config) -> ET.Element:
    if cfg.advanced_xml.exists():
        try:
            return ET.parse(cfg.advanced_xml).getroot()
        except ET.ParseError:
            pass
    return ET.Element("advancedsettings")


def _save_advanced_root(cfg: Config, root: ET.Element) -> None:
    xmlcompat.indent(root, space="  ")
    tree = ET.ElementTree(root)
    cfg.advanced_xml.parent.mkdir(parents=True, exist_ok=True)
    tree.write(cfg.advanced_xml, encoding="utf-8", xml_declaration=True)


def has_deprecated_cache_tag(cfg: Config) -> bool:
    if not cfg.advanced_xml.exists():
        return False
    try:
        root = ET.parse(cfg.advanced_xml).getroot()
        return root.find("./cache") is not None
    except ET.ParseError:
        return False


def remove_deprecated_cache_tag(cfg: Config) -> bool:
    if not cfg.advanced_xml.exists():
        return False
    root = _load_advanced_root(cfg)
    cache_el = root.find("./cache")
    if cache_el is None:
        return False
    root.remove(cache_el)
    _save_advanced_root(cfg, root)
    logger.notify(cfg.addon_name, "Usunięto przestarzały tag <cache> z advancedsettings.xml")
    return True


def configure_network_timeouts(cfg: Config) -> None:
    """Konfiguruje opcje sieciowe advancedsettings.xml nadal wspierane w Kodi 21."""
    options = [
        ("Zalecane dla TV / streamingu (timeout 15s, lowspeed 15s, playlist 20s)", (15, 15, 20)),
        ("Tolerancyjne dla słabego łącza (timeout 30s, lowspeed 30s, playlist 45s)", (30, 30, 45)),
        ("Domyślne Kodi (usuń własne limity sieciowe)", None),
    ]
    idx = xbmcgui.Dialog().select("Limity sieciowe (advancedsettings.xml)", [o[0] for o in options])
    if idx < 0:
        return

    root = _load_advanced_root(cfg)
    net_el = root.find("./network")
    pl_el = root.find("./playlisttimeout")
    chosen = options[idx][1]

    if chosen is None:
        if net_el is not None:
            root.remove(net_el)
        if pl_el is not None:
            root.remove(pl_el)
    else:
        curl_timeout, low_speed, pl_timeout = chosen
        if net_el is None:
            net_el = ET.SubElement(root, "network")
        for tag, val in (("curlclienttimeout", curl_timeout), ("curllowspeedtime", low_speed)):
            el = net_el.find(tag)
            if el is None:
                el = ET.SubElement(net_el, tag)
            el.text = str(val)
        if pl_el is None:
            pl_el = ET.SubElement(root, "playlisttimeout")
        pl_el.text = str(pl_timeout)

    _save_advanced_root(cfg, root)
    logger.notify(cfg.addon_name, "Zapisano advancedsettings.xml (wymagany restart Kodi)")


def view_advanced_xml(cfg: Config) -> None:
    if not cfg.advanced_xml.exists():
        xbmcgui.Dialog().ok(cfg.addon_name, "Plik advancedsettings.xml obecnie nie istnieje.")
        return
    logger.view_file("advancedsettings.xml", cfg.advanced_xml)


def remove_advanced_xml(cfg: Config) -> None:
    if not cfg.advanced_xml.exists():
        logger.notify(cfg.addon_name, "Plik advancedsettings.xml nie istnieje.")
        return
    if xbmcgui.Dialog().yesno(cfg.addon_name, "Czy usunąć plik advancedsettings.xml?"):
        cfg.advanced_xml.unlink(missing_ok=True)
        logger.notify(cfg.addon_name, "Usunięto advancedsettings.xml")
