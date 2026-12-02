# -*- coding: utf-8 -*-
"""Narzędzia sieciowe i systemowe: naprawiony SpeedTest, skaner repo/źródeł i info systemowe."""

from __future__ import annotations

from statistics import median
import time
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET
import xbmc
import xbmcgui

from resources.libs import cache_settings, downloader, kodi_rpc, logger, maintenance
from resources.libs.config import Config, format_size


def run_speedtest(cfg: Config) -> None:
    """Mierzy ping, pobieranie i wysyłanie w czystym Pythonie 3 (serwer Cloudflare)."""
    progress = xbmcgui.DialogProgress()
    progress.create("SpeedTest Kodi 21", "Pomiar opóźnienia (ping)...")

    ping_samples: list[float] = []
    try:
        for _ in range(3):
            if progress.iscanceled():
                progress.close()
                return
            t0 = time.perf_counter()
            req = Request("https://speed.cloudflare.com/__down?bytes=0", headers={"User-Agent": downloader.USER_AGENT})
            with urlopen(req, timeout=8) as resp:
                resp.read()
            ping_samples.append((time.perf_counter() - t0) * 1000.0)

        ping_ms = median(ping_samples)

        progress.update(25, f"Ping: {ping_ms:.1f} ms\nTest pobierania (15 MB)...")
        dl_bytes = 15 * 1024 * 1024
        t_dl_start = time.perf_counter()
        downloaded = 0
        req_dl = Request(
            f"https://speed.cloudflare.com/__down?bytes={dl_bytes}",
            headers={"User-Agent": downloader.USER_AGENT},
        )
        with urlopen(req_dl, timeout=25) as resp:
            while True:
                if progress.iscanceled():
                    progress.close()
                    return
                chunk = resp.read(65536)
                if not chunk:
                    break
                downloaded += len(chunk)
                pct = 25 + int((downloaded / dl_bytes) * 45)
                progress.update(min(70, pct), f"Pobieranie: {format_size(downloaded)} / {format_size(dl_bytes)}")
        dl_elapsed = max(0.05, time.perf_counter() - t_dl_start)
        dl_mbps = (downloaded * 8.0) / (dl_elapsed * 1_000_000.0)

        progress.update(75, f"Pobieranie: {dl_mbps:.2f} Mbps\nTest wysyłania (2 MB)...")
        up_payload = b"0" * (2 * 1024 * 1024)
        t_up_start = time.perf_counter()
        req_up = Request(
            "https://speed.cloudflare.com/__up",
            data=up_payload,
            headers={"User-Agent": downloader.USER_AGENT, "Content-Type": "application/octet-stream"},
            method="POST",
        )
        with urlopen(req_up, timeout=25) as resp:
            resp.read()
        up_elapsed = max(0.05, time.perf_counter() - t_up_start)
        up_mbps = (len(up_payload) * 8.0) / (up_elapsed * 1_000_000.0)

        progress.update(100, "Zakończono SpeedTest")
        progress.close()

        summary = (
            f"[B]Wyniki SpeedTest (Cloudflare):[/B]\n\n"
            f"• Opóźnienie (Ping): [COLOR deepskyblue]{ping_ms:.1f} ms[/COLOR]\n"
            f"• Pobieranie: [COLOR springgreen]{dl_mbps:.2f} Mbps[/COLOR]\n"
            f"• Wysyłanie: [COLOR gold]{up_mbps:.2f} Mbps[/COLOR]"
        )
        logger.write_wizlog(cfg, f"SpeedTest: ping={ping_ms:.1f}ms, down={dl_mbps:.2f}Mbps, up={up_mbps:.2f}Mbps")
        xbmcgui.Dialog().ok("Wyniki SpeedTest", summary)
    except Exception as exc:
        progress.close()
        xbmcgui.Dialog().ok("SpeedTest — Błąd", f"Nie udało się wykonać testu prędkości:\n{exc}")


def scan_repositories(cfg: Config) -> None:
    """Skanuje zainstalowane repozytoria Kodi pod kątem martwych adresów addons.xml."""
    if not cfg.addons_dir.exists():
        return
    repo_dirs = sorted(p for p in cfg.addons_dir.iterdir() if p.is_dir() and p.name.startswith("repository."))
    if not repo_dirs:
        xbmcgui.Dialog().ok(cfg.addon_name, "Brak zainstalowanych repozytoriów.")
        return

    progress = xbmcgui.DialogProgress()
    progress.create("Skaner repozytoriów", "Sprawdzanie adresów...")
    lines: list[str] = []
    total = len(repo_dirs)

    for idx, repo_dir in enumerate(repo_dirs, start=1):
        if progress.iscanceled():
            break
        progress.update(int(idx * 100 / total), f"Sprawdzanie: {repo_dir.name}")
        addon_xml = repo_dir / "addon.xml"
        if not addon_xml.exists():
            lines.append(f"[BRAK addon.xml] {repo_dir.name}")
            continue
        try:
            root = ET.parse(addon_xml).getroot()
            urls = [el.text.strip() for el in root.findall(".//info") if el.text]
            if not urls:
                lines.append(f"[STARY SCHEMAT / BRAK <info>] {repo_dir.name}")
                continue
            for url in urls:
                ok, status = downloader.check_url_status(url)
                mark = "OK" if ok else f"BŁĄD ({status})"
                lines.append(f"[{mark}] {repo_dir.name} -> {url}")
        except ET.ParseError as exc:
            lines.append(f"[BŁĄD XML] {repo_dir.name}: {exc}")

    progress.close()
    xbmcgui.Dialog().textviewer("Raport skanera repozytoriów", "\n".join(lines))


def scan_sources(cfg: Config) -> None:
    """Sprawdza dostępność adresów HTTP(S) wpisanych w userdata/sources.xml."""
    if not cfg.sources_xml.exists():
        xbmcgui.Dialog().ok(cfg.addon_name, "Plik sources.xml nie istnieje.")
        return
    try:
        root = ET.parse(cfg.sources_xml).getroot()
    except ET.ParseError as exc:
        xbmcgui.Dialog().ok(cfg.addon_name, f"Błąd odczytu sources.xml:\n{exc}")
        return

    paths = [el.text.strip() for el in root.findall(".//source/path") if el.text and el.text.strip().startswith(("http://", "https://"))]
    if not paths:
        xbmcgui.Dialog().ok(cfg.addon_name, "Brak źródeł HTTP/HTTPS w sources.xml.")
        return

    lines = []
    for url in paths:
        ok, status = downloader.check_url_status(url)
        mark = "OK" if ok else f"BŁĄD ({status})"
        lines.append(f"[{mark}] {url}")
    xbmcgui.Dialog().textviewer("Raport źródeł (sources.xml)", "\n".join(lines))


def show_system_info(cfg: Config) -> None:
    """Wyświetla podsumowanie systemu, sieci, zajętości miejsca i bufora Kodi 21."""
    kodi_ver = xbmc.getInfoLabel("System.BuildVersion") or "Nieznana"
    os_ver = xbmc.getInfoLabel("System.OSVersionInfo") or "Nieznany"
    plat = cfg.detect_platform().upper()
    ip_addr = xbmc.getIPAddress() or "Brak"
    free_mem = xbmc.getInfoLabel("System.Memory(free)") or "?"
    total_mem = xbmc.getInfoLabel("System.Memory(total)") or "?"
    skin_name = xbmc.getSkinDir() or "?"

    fc = cache_settings.get_current_filecache()
    info = (
        f"[B]System i Kodi:[/B]\n"
        f"• Platforma: {plat}\n"
        f"• Wersja Kodi: {kodi_ver}\n"
        f"• System: {os_ver}\n"
        f"• Aktywna skórka: {skin_name}\n"
        f"• Adres IP: {ip_addr}\n"
        f"• Pamięć RAM: wolne {free_mem} / razem {total_mem}\n\n"
        f"[B]Zajętość katalogów Kodi:[/B]\n"
        f"• Addons: {format_size(maintenance.dir_size(cfg.addons_dir))}\n"
        f"• Userdata: {format_size(maintenance.dir_size(cfg.userdata))}\n"
        f"• Thumbnails: {format_size(maintenance.dir_size(cfg.thumbnails_dir))}\n"
        f"• Packages (.zip): {format_size(maintenance.dir_size(cfg.packages_dir))}\n"
        f"• Temp / Cache: {format_size(maintenance.dir_size(cfg.temp_dir))}\n\n"
        f"[B]Buforowanie Kodi 21 (filecache):[/B]\n"
        f"• Tryb buforowania: {fc.get('buffermode')}\n"
        f"• Pamięć bufora: {fc.get('memorysize')} MB\n"
        f"• Read factor: {fc.get('readfactor')} (0 = Adaptacyjny)\n"
        f"• Chunk size: {fc.get('chunksize')} B"
    )
    xbmcgui.Dialog().textviewer("Informacje o systemie", info)


def toggle_unknown_sources(cfg: Config) -> None:
    current = bool(kodi_rpc.get_setting("addons.unknownsources"))
    new_val = not current
    if kodi_rpc.set_setting("addons.unknownsources", new_val):
        stan = "WŁĄCZONE" if new_val else "WYŁĄCZONE"
        logger.notify(cfg.addon_name, f"Nieznane źródła: {stan}")
    else:
        logger.notify(cfg.addon_name, "Nie udało się zmienić opcji Nieznane źródła.", xbmcgui.NOTIFICATION_ERROR)


def toggle_addon_updates_mode(cfg: Config) -> None:
    options = [
        (0, "Aktualizuj automatycznie"),
        (1, "Powiadamiaj, ale nie instaluj automatycznie"),
        (2, "Nigdy nie sprawdzaj aktualizacji"),
    ]
    idx = xbmcgui.Dialog().select("Tryb aktualizacji wtyczek w Kodi", [o[1] for o in options])
    if idx >= 0 and kodi_rpc.set_setting("general.addonupdates", options[idx][0]):
        logger.notify(cfg.addon_name, f"Ustawiono: {options[idx][1]}")
