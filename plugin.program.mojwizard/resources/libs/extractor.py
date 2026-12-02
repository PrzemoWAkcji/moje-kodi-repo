# -*- coding: utf-8 -*-
"""Bezpieczne rozpakowywanie archiwów ZIP dla buildów, kopii i wtyczek."""

from __future__ import annotations

from pathlib import Path
import shutil
from typing import Iterable
import zipfile
import xbmcgui


def _is_safe_target(base_dir: Path, target: Path) -> bool:
    base_resolved = base_dir.resolve()
    target_resolved = target.resolve()
    return target_resolved == base_resolved or base_resolved in target_resolved.parents


def _is_excluded(rel_posix: str, excluded_prefixes: Iterable[str]) -> bool:
    norm = rel_posix.lstrip("/")
    return any(norm == pref or norm.startswith(pref.rstrip("/") + "/") for pref in excluded_prefixes)


def extract_zip(
    zip_path: Path,
    dest_dir: Path,
    title: str = "Rozpakowywanie archiwum",
    excluded_prefixes: Iterable[str] = (),
) -> tuple[bool, int]:
    """Rozpakowuje archiwum ZIP do dest_dir z ochroną ścieżek i paskiem postępu."""
    if not zip_path.exists():
        return (False, 0)

    dest_dir.mkdir(parents=True, exist_ok=True)
    progress = xbmcgui.DialogProgress()
    progress.create(title, f"Analiza archiwum:\n{zip_path.name}")
    extracted_count = 0

    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            members = [m for m in zf.infolist() if not m.is_dir()]
            total = max(1, len(members))
            for idx, member in enumerate(members, start=1):
                if progress.iscanceled():
                    progress.close()
                    return (False, extracted_count)

                rel_name = member.filename.replace("\\", "/").lstrip("/")
                if not rel_name or _is_excluded(rel_name, excluded_prefixes):
                    continue

                target = dest_dir / rel_name
                if not _is_safe_target(dest_dir, target):
                    # Pomijamy wpisy próbujące wyjść poza katalog docelowy (path traversal)
                    continue

                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(member, "r") as src, target.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
                extracted_count += 1

                if idx == 1 or idx % 15 == 0 or idx == total:
                    pct = int(idx * 100 / total)
                    progress.update(pct, f"Plik {idx}/{total}:\n{rel_name[:70]}")
    except (zipfile.BadZipFile, OSError) as exc:
        progress.close()
        xbmcgui.Dialog().ok(title, f"Błąd rozpakowywania:\n{exc}")
        return (False, extracted_count)

    progress.close()
    return (True, extracted_count)
