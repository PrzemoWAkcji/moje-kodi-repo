# -*- coding: utf-8 -*-
"""Pobieranie plików i manifestów JSON z użyciem wbudowanego urllib Pythona 3."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Optional
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
import xbmcgui

from resources.libs.config import format_size

USER_AGENT = "MojWizardKodi21/1.0 (Kodi Omega)"


def fetch_text(url: str, timeout: int = 12) -> Optional[str]:
    """Pobiera treść tekstową spod podanego URL lub zwraca None przy błędzie."""
    req = Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urlopen(req, timeout=timeout) as resp:
            return resp.read().decode("utf-8", errors="replace")
    except (HTTPError, URLError, TimeoutError, ValueError):
        return None


def fetch_json(url: str, timeout: int = 12) -> Optional[dict[str, Any]]:
    """Pobiera i parsuje JSON z URL."""
    text = fetch_text(url, timeout=timeout)
    if not text:
        return None
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def check_url_status(url: str, timeout: int = 8) -> tuple[bool, int | str]:
    """Sprawdza dostępność adresu HTTP(S), zwracając (ok, status_lub_błąd)."""
    req = Request(url, headers={"User-Agent": USER_AGENT}, method="HEAD")
    try:
        with urlopen(req, timeout=timeout) as resp:
            return (200 <= resp.status < 400, resp.status)
    except HTTPError as exc:
        if exc.code == 405:
            # Niektóre serwery nie wspierają HEAD -> próba GET z szybkim zamknięciem
            try:
                req_get = Request(url, headers={"User-Agent": USER_AGENT})
                with urlopen(req_get, timeout=timeout) as resp:
                    return (200 <= resp.status < 400, resp.status)
            except Exception as exc2:
                return (False, str(exc2))
        return (False, exc.code)
    except Exception as exc:
        return (False, str(exc))


def download_file(
    url: str,
    dest: Path,
    title: str = "Pobieranie pliku",
    expected_sha256: str = "",
    timeout: int = 25,
) -> bool:
    """Pobiera plik na dysk z paskiem postępu Kodi oraz opcjonalną weryfikacją SHA-256."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = Request(url, headers={"User-Agent": USER_AGENT})
    progress = xbmcgui.DialogProgress()
    progress.create(title, f"Łączenie z:\n{url}")
    hasher = hashlib.sha256()

    try:
        with urlopen(req, timeout=timeout) as resp:
            total = int(resp.headers.get("Content-Length") or 0)
            downloaded = 0
            chunk_size = 65536
            with dest.open("wb") as out:
                while True:
                    if progress.iscanceled():
                        progress.close()
                        dest.unlink(missing_ok=True)
                        return False
                    chunk = resp.read(chunk_size)
                    if not chunk:
                        break
                    out.write(chunk)
                    hasher.update(chunk)
                    downloaded += len(chunk)
                    if total > 0:
                        pct = min(100, int(downloaded * 100 / total))
                        msg = f"Pobrano: {format_size(downloaded)} / {format_size(total)}"
                    else:
                        pct = 50
                        msg = f"Pobrano: {format_size(downloaded)}"
                    progress.update(pct, msg)
    except Exception as exc:
        progress.close()
        dest.unlink(missing_ok=True)
        xbmcgui.Dialog().ok(title, f"Błąd pobierania:\n{exc}")
        return False

    progress.close()
    if expected_sha256:
        actual = hasher.hexdigest().lower()
        if actual != expected_sha256.strip().lower():
            dest.unlink(missing_ok=True)
            xbmcgui.Dialog().ok(
                title,
                f"Nieprawidłowa suma kontrolna SHA-256.\nOczekiwano: {expected_sha256}\nOtrzymano: {actual}",
            )
            return False
    return True
