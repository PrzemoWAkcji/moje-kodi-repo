# -*- coding: utf-8 -*-
"""Obsługa logów Wizarda oraz diagnostyka pliku kodi.log."""

from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import re
from urllib.request import Request, urlopen
import xbmc
import xbmcgui

from resources.libs import kodi_rpc
from resources.libs.config import Config, format_size

ERROR_PATTERN = re.compile(r"\b(ERROR|CRITICAL|FATAL)\b|Traceback \(most recent call last\):")
_CREDENTIAL_URL_RE = re.compile(r"(https?|smb|nfs|ftp|sftp)://([^:/@\s]+):([^/@\s]+)@")
_XML_SECRET_RE = re.compile(r"(<(?:password|pass|token|apikey|api_key|secret)[^>]*>)([^<]+)(</[^>]+>)", re.IGNORECASE)
_KV_SECRET_RE = re.compile(r"((?:password|passwd|token|api_key|apikey|authorization)=)([^\s&\"']+)", re.IGNORECASE)
_BEARER_RE = re.compile(r"(Bearer\s+)([A-Za-z0-9._\-]+)", re.IGNORECASE)


def write_wizlog(cfg: Config, message: str, level: str = "INFO") -> None:
    """Dopisuje wpis do lokalnego pliku loga Wizarda oraz loguje do Kodi."""
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] [{level}] {message}\n"
    try:
        with cfg.wizard_log.open("a", encoding="utf-8") as fh:
            fh.write(line)
    except OSError:
        pass
    xbmc_level = xbmc.LOGERROR if level == "ERROR" else xbmc.LOGINFO
    xbmc.log(f"[{cfg.addon_id}] {message}", xbmc_level)


def notify(title: str, message: str, icon: str = xbmcgui.NOTIFICATION_INFO, duration_ms: int = 3500) -> None:
    xbmcgui.Dialog().notification(title, message, icon, duration_ms)


def find_kodi_log(cfg: Config) -> Path | None:
    for name in ("kodi.log", "xbmc.log"):
        candidate = cfg.log_dir / name
        if candidate.exists():
            return candidate
    return None


def parse_log_errors(log_path: Path, max_entries: int = 80) -> list[str]:
    """Wyciąga bloki błędów oraz tracebacki Pythona z kodi.log."""
    if not log_path or not log_path.exists():
        return []
    lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
    blocks: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if ERROR_PATTERN.search(line):
            block = [line]
            # Dołącz kolejne wcięte linie tracebacka lub kontekstu błędu
            j = i + 1
            while j < len(lines) and (lines[j].startswith(" ") or lines[j].startswith("\t") or "Error:" in lines[j]):
                block.append(lines[j])
                j += 1
                if len(block) >= 18:
                    break
            blocks.append("\n".join(block))
            i = j
        else:
            i += 1
    return blocks[-max_entries:]


def count_kodi_errors(cfg: Config) -> int:
    log_path = find_kodi_log(cfg)
    if not log_path:
        return 0
    return len(parse_log_errors(log_path, max_entries=500))


def view_errors(cfg: Config, last_only: bool = False) -> None:
    log_path = find_kodi_log(cfg)
    if not log_path:
        xbmcgui.Dialog().ok(cfg.addon_name, "Nie znaleziono pliku kodi.log.")
        return
    blocks = parse_log_errors(log_path)
    if not blocks:
        xbmcgui.Dialog().ok(cfg.addon_name, "Brak błędów (ERROR / EXCEPTION) w aktualnym kodi.log.")
        return
    if last_only:
        xbmcgui.Dialog().textviewer("Ostatni błąd w kodi.log", blocks[-1])
        return
    separator = "\n" + ("-" * 60) + "\n"
    text = f"Znaleziono błędów: {len(blocks)} (najnowsze na dole)\n{separator}" + separator.join(blocks)
    xbmcgui.Dialog().textviewer("Błędy w kodi.log", text)


def view_file(title: str, path: Path, tail_bytes: int = 120_000) -> None:
    if not path or not path.exists():
        xbmcgui.Dialog().ok(title, f"Plik nie istnieje:\n{path}")
        return
    raw = path.read_bytes()
    if len(raw) > tail_bytes:
        raw = raw[-tail_bytes:]
        prefix = f"[... wyświetlono końcowe {format_size(tail_bytes)} ...]\n\n"
    else:
        prefix = ""
    text = prefix + raw.decode("utf-8", errors="replace")
    xbmcgui.Dialog().textviewer(title, text)


def toggle_debug(cfg: Config) -> None:
    current = kodi_rpc.get_setting("debug.showloginfo")
    new_val = not bool(current)
    if kodi_rpc.set_setting("debug.showloginfo", new_val):
        stan = "WŁĄCZONY" if new_val else "WYŁĄCZONY"
        notify(cfg.addon_name, f"Tryb Debug Log: {stan}")
    else:
        notify(cfg.addon_name, "Nie udało się zmienić ustawienia Debug Log.", xbmcgui.NOTIFICATION_ERROR)


def clear_wizard_log(cfg: Config) -> None:
    if cfg.wizard_log.exists():
        cfg.wizard_log.unlink()
    notify(cfg.addon_name, "Log Wizarda został wyczyszczony.")


def redact_sensitive_log(text: str) -> str:
    """Ukrywa hasła, tokeny i klucze API przed wysłaniem loga na serwer pastebin."""
    masked = _CREDENTIAL_URL_RE.sub(r"\1://\2:***@", text)
    masked = _XML_SECRET_RE.sub(r"\1***\3", masked)
    masked = _KV_SECRET_RE.sub(r"\1***", masked)
    masked = _BEARER_RE.sub(r"\1***", masked)
    return masked


def upload_log_to_paste(cfg: Config, max_bytes: int = 500_000, previous: bool = False) -> str | None:
    """Wysyła zamaskowany log na oficjalny serwer paste.kodi.tv i zwraca URL.

    previous=True wysyła kodi.old.log - log poprzedniej sesji, czyli tej, w której Kodi
    się wywaliło (po ponownym uruchomieniu Kodi zaczyna nowy kodi.log).
    """
    if previous:
        log_path = next((cfg.log_dir / n for n in ("kodi.old.log", "xbmc.old.log") if (cfg.log_dir / n).exists()), None)
        missing = "Nie znaleziono kodi.old.log (log sprzed ostatniego uruchomienia Kodi)."
    else:
        log_path = find_kodi_log(cfg)
        missing = "Nie znaleziono pliku kodi.log."
    if not log_path or not log_path.exists():
        xbmcgui.Dialog().ok(cfg.addon_name, missing)
        return None

    raw = log_path.read_bytes()
    if len(raw) > max_bytes:
        raw = raw[-max_bytes:]
    clean_text = redact_sensitive_log(raw.decode("utf-8", errors="replace"))

    req = Request(
        "https://paste.kodi.tv/documents",
        data=clean_text.encode("utf-8"),
        headers={"User-Agent": "MojWizardKodi/1.1", "Content-Type": "text/plain; charset=utf-8"},
        method="POST",
    )
    try:
        with urlopen(req, timeout=20) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))
        key = payload.get("key")
        if not key:
            raise ValueError("Brak klucza w odpowiedzi paste.kodi.tv")
        url = f"https://paste.kodi.tv/{key}"
        write_wizlog(cfg, f"Wysłano log na {url}")
        xbmcgui.Dialog().ok(
            "Log wysłany (paste.kodi.tv)",
            f"Hasła i tokeny zostały ukryte.\nOtwórz ten adres na telefonie lub komputerze:\n\n[B]{url}[/B]",
        )
        return url
    except Exception as exc:
        xbmcgui.Dialog().ok(cfg.addon_name, f"Nie udało się wysłać loga:\n{exc}")
        return None


def search_kodi_log_dialog(cfg: Config) -> None:
    """Przeszukuje kodi.log po wpisanej frazie i wyświetla pasujące linie."""
    log_path = find_kodi_log(cfg)
    if not log_path or not log_path.exists():
        xbmcgui.Dialog().ok(cfg.addon_name, "Nie znaleziono pliku kodi.log.")
        return
    query = xbmcgui.Dialog().input("Szukaj w kodi.log (np. nazwa wtyczki lub ERROR)")
    if not query:
        return
    needle = query.lower()
    matches = [
        f"L{idx}: {line}"
        for idx, line in enumerate(log_path.read_text(encoding="utf-8", errors="replace").splitlines(), start=1)
        if needle in line.lower()
    ]
    if not matches:
        xbmcgui.Dialog().ok(cfg.addon_name, f"Brak dopasowań dla frazy: {query}")
        return
    header = f"Wyniki dla '{query}' ({len(matches)} linii, ostatnie 200):\n" + ("-" * 60) + "\n"
    xbmcgui.Dialog().textviewer("Wyniki wyszukiwania w kodi.log", header + "\n".join(matches[-200:]))
