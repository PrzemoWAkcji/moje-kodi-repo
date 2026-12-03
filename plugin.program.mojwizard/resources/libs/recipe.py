# -*- coding: utf-8 -*-
"""Build "z przepisu": repozytoria autorów + lista dodatków instalowanych na urządzeniu.

Zamiast trzymać kopie dodatków w paczce (które się starzeją), build opisuje:
  - "repositories": [{"id", "url", opcjonalnie "index" + "match"}] – ZIP-y repozytoriów,
  - "addons": ["skin.arctic.fuse.3", ...] – dodatki instalowane z tych repozytoriów,
  - "skin": id skórki ustawianej na końcu.
Kodi sam dociąga zależności i potem aktualizuje wszystko z repozytoriów autorów.
"""

from __future__ import annotations

import re
import time
from urllib.parse import urljoin
from xml.etree import ElementTree as ET
import zipfile

import xbmc
import xbmcgui

from resources.libs import downloader, extractor, kodi_rpc, logger
from resources.libs.config import Config

ADDON_TIMEOUT_S = 240
REPO_REFRESH_S = 14
AVAILABLE_TIMEOUT_S = 180
REFRESH_AGAIN_AFTER_S = 20
ANY_REPOSITORY = 1  # addons.updatemode: 0 = tylko oficjalne, 1 = dowolne repozytoria
YESNO_DIALOG = "yesnodialog"
YES_BUTTON_ID = 11
# "language" w manifeście builda -> dodatek języka Kodi oraz nazwy preferowanego dźwięku i napisów.
# Wartości locale.audiolanguage/locale.subtitlelanguage to angielskie nazwy języków używane przez Kodi.
LANGUAGE_PRESETS = {
    "pl": {"addon": "resource.language.pl_pl", "audio": "Polish", "subtitle": "Polish"},
    "en": {"addon": "resource.language.en_gb", "audio": "English", "subtitle": "English"},
}


def _log(msg: str) -> None:
    xbmc.log(f"[mojwizard.recipe] {msg}", xbmc.LOGINFO)


def has_addon(addon_id: str) -> bool:
    """Sprawdza, czy dodatek jest zainstalowany i włączony (z obejściem lowercase w System.HasAddon)."""
    if xbmc.getCondVisibility(f"System.HasAddon({addon_id})"):
        return True
    # GUIInfoManager w Kodi zamienia System.HasAddon(...) na małe litery, więc ID z wielkimi
    # literami (np. plugin.video.TVP.pl, plugin.video.cdaplMB) weryfikujemy przez JSON-RPC.
    details = kodi_rpc.rpc_call(
        "Addons.GetAddonDetails",
        {"addonid": addon_id, "properties": ["installed", "enabled"]},
    )
    addon = details.get("result", {}).get("addon") or {}
    return bool(addon.get("installed") and addon.get("enabled", False))


def resolve_repo_url(repo: dict) -> str:
    """Zwraca URL ZIP-a repozytorium; z "index"+"match" wybiera najnowszą wersję ze strony."""
    url = str(repo.get("url", "")).strip()
    index = str(repo.get("index", "")).strip()
    pattern = str(repo.get("match", "")).strip()
    if index and pattern:
        page = downloader.fetch_text(index)
        if page:
            found = sorted(set(re.findall(pattern, page)), key=_version_key)
            if found:
                return urljoin(index, found[-1])
    return url


def known_addons() -> set[str]:
    """Id dodatków znanych Kodi: zainstalowanych i dostępnych w repozytoriach."""
    res = kodi_rpc.rpc_call("Addons.GetAddons", {"installed": "all"})
    return {a.get("addonid", "") for a in res.get("result", {}).get("addons", []) or []}


def wait_until_available(addon_ids: list[str], progress, timeout_s: int = AVAILABLE_TIMEOUT_S) -> list[str]:
    """Czeka, aż Kodi wczyta repozytoria i zobaczy dodatki z przepisu. Zwraca brakujące."""
    monitor = xbmc.Monitor()
    deadline = time.monotonic() + timeout_s
    missing = [a for a in addon_ids if not has_addon(a)]
    refreshed_again = False
    started = time.monotonic()
    while missing and time.monotonic() < deadline:
        if not refreshed_again and time.monotonic() - started > REFRESH_AGAIN_AFTER_S:
            refreshed_again = True
            xbmc.executebuiltin("UpdateAddonRepos")
        known = known_addons()
        missing = [a for a in missing if a not in known]
        if not missing:
            break
        waited = int(time.monotonic() - started)
        progress.update(32, f"Kodi wczytuje repozytoria ({waited}s)... Niewidoczne jeszcze: {', '.join(missing[:3])}")
        if monitor.waitForAbort(3) or progress.iscanceled():
            break
    if missing:
        _log(f"niewidoczne w repozytoriach po {timeout_s}s: {missing}")
    return missing


def _version_key(name: str) -> tuple[int, ...]:
    return tuple(int(n) for n in re.findall(r"\d+", name))


def _confirm_dialogs() -> None:
    """Potwierdza okna "Czy zainstalować?" / "Zachować skórkę?" otwierane przez Kodi."""
    if xbmc.getCondVisibility(f"Window.IsTopMost({YESNO_DIALOG})"):
        xbmc.executebuiltin(f"SendClick({YESNO_DIALOG},{YES_BUTTON_ID})")


def _detect_zip_addon_id(zip_path) -> str | None:
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            for name in zf.namelist():
                parts = name.replace("\\", "/").strip("/").split("/")
                if len(parts) == 2 and parts[1] == "addon.xml":
                    root = ET.fromstring(zf.read(name))
                    return root.attrib.get("id")
    except Exception:
        return None
    return None


def install_repositories(cfg: Config, repos: list[dict], progress) -> list[str]:
    """Pobiera i rozpakowuje repozytoria do addons/, włącza je i odświeża. Zwraca listę błędów."""
    errors: list[str] = []
    cfg.packages_dir.mkdir(parents=True, exist_ok=True)
    new_ids: list[str] = []
    for i, repo in enumerate(repos):
        repo_id = str(repo.get("id", "")).strip()
        if not repo_id:
            continue
        progress.update(int(5 + 25 * i / max(len(repos), 1)), f"Repozytorium: {repo_id}")
        if not repo.get("detect_id") and has_addon(repo_id):
            continue
        url = resolve_repo_url(repo)
        _log(f"repozytorium {repo_id}: {url}")
        if not url:
            errors.append(f"{repo_id}: brak adresu ZIP")
            continue
        dest = cfg.packages_dir / f"{repo_id}.zip"
        if not downloader.download_file(url, dest, title=f"Pobieranie: {repo_id}"):
            errors.append(f"{repo_id}: nie udało się pobrać {url}")
            continue
        real_id = _detect_zip_addon_id(dest) or repo_id
        if has_addon(real_id):
            dest.unlink(missing_ok=True)
            continue
        ok, _ = extractor.extract_zip(dest, cfg.addons_dir, title=f"Instalacja: {real_id}")
        dest.unlink(missing_ok=True)
        if ok:
            new_ids.append(real_id)
        else:
            errors.append(f"{real_id}: błąd rozpakowania")

    monitor = xbmc.Monitor()
    if new_ids:
        xbmc.executebuiltin("UpdateLocalAddons")
        if monitor.waitForAbort(3):
            errors.append("przerwano (zamykanie Kodi)")
            return errors
        for repo_id in new_ids:
            kodi_rpc.set_addon_enabled(repo_id, True)
        # Krótka pauza po włączeniu wielu repo, żeby UpdateAddonRepos nie zderzył się z automatycznym triggerem pierwszego repo
        monitor.waitForAbort(2)
    xbmc.executebuiltin("UpdateAddonRepos")
    progress.update(30, "Odświeżanie repozytoriów...")
    if monitor.waitForAbort(REPO_REFRESH_S if new_ids else 3):
        errors.append("przerwano (zamykanie Kodi)")
    return errors


def install_addon(addon_id: str, timeout_s: int = ADDON_TIMEOUT_S) -> bool:
    """Instaluje dodatek z repozytoriów (InstallAddon) i czeka, aż Kodi go zainstaluje."""
    if has_addon(addon_id):
        return True
    _log(f"instalacja {addon_id}")
    # Dodatki dostarczane z Kodi (np. inputstream.adaptive na Windows) bywają tylko wyłączone
    if kodi_rpc.set_addon_enabled(addon_id, True) and has_addon(addon_id):
        return True
    xbmc.executebuiltin(f"InstallAddon({addon_id})")
    monitor = xbmc.Monitor()
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        _confirm_dialogs()
        if has_addon(addon_id):
            return True
        # Kodi zgłasza błąd instalacji (np. niespełniona zależność) oknem OK - nie czekamy do limitu
        if xbmc.getCondVisibility("Window.IsActive(okdialog)"):
            _log(f"{addon_id}: Kodi zgłosił błąd instalacji (szczegóły w kodi.log)")
            xbmc.executebuiltin("Dialog.Close(okdialog)")
            monitor.waitForAbort(1)
            return has_addon(addon_id)
        if monitor.waitForAbort(1):
            return False
    return has_addon(addon_id)


def apply_skin(skin_id: str) -> bool:
    """Ustawia skórkę i potwierdza okno "Zachować tę zmianę?" (Kodi cofa zmianę po ~10 s bez potwierdzenia)."""
    if not has_addon(skin_id):
        _log(f"skórka {skin_id} nie jest zainstalowana")
        return False
    monitor = xbmc.Monitor()
    for attempt in range(2):
        kodi_rpc.set_addon_enabled(skin_id, True)
        res = kodi_rpc.rpc_call("Settings.SetSettingValue", {"setting": "lookandfeel.skin", "value": skin_id})
        _log(f"zmiana skórki na {skin_id} (próba {attempt + 1}): {res}")
        confirmed = False
        for _ in range(48):
            if monitor.waitForAbort(0.25):
                return False
            if xbmc.getCondVisibility(f"Window.IsActive({YESNO_DIALOG})"):
                xbmc.executebuiltin(f"SendClick({YESNO_DIALOG},{YES_BUTTON_ID})")
                confirmed = True
                _log("potwierdzono zachowanie skórki")
                if monitor.waitForAbort(0.5):
                    return False
                if not xbmc.getCondVisibility(f"Window.IsActive({YESNO_DIALOG})"):
                    break
        for _ in range(3):
            if monitor.waitForAbort(1):
                return False
            current = xbmc.getSkinDir()
            rpc_skin = kodi_rpc.get_setting("lookandfeel.skin")
            if current == skin_id or rpc_skin == skin_id:
                _log(f"aktywna skórka: {current} / rpc={rpc_skin} (potwierdzenie: {confirmed})")
                return True
        _log(f"aktywna skórka po próbie {attempt + 1}: {xbmc.getSkinDir()} / rpc={kodi_rpc.get_setting('lookandfeel.skin')}")
    return False


def apply_language(build: dict) -> None:
    """Ustawia język interfejsu Kodi oraz preferowany dźwięk i napisy z pola "language" builda.

    Język interfejsu zmienia się po restarcie Kodi (Wizard proponuje zamknięcie po instalacji),
    a gdy dodatek języka nie jest zainstalowany na tym urządzeniu - pomijamy go i zostawiamy
    dotychczasowy język, żeby nie zepsuć interfejsu.
    """
    code = str(build.get("language", "")).strip().lower()
    preset = LANGUAGE_PRESETS.get(code)
    if not preset:
        if code:
            _log(f"nieznany język builda: {code}")
        return
    language_addon = preset["addon"]
    if has_addon(language_addon):
        if kodi_rpc.set_setting("locale.language", language_addon):
            _log(f"język interfejsu: {language_addon}")
        else:
            _log(f"nie udało się ustawić języka interfejsu: {language_addon}")
    else:
        _log(f"dodatek języka {language_addon} niedostępny - język interfejsu bez zmian")
    for setting, value in (
        ("locale.audiolanguage", preset["audio"]),
        ("locale.subtitlelanguage", preset["subtitle"]),
    ):
        if kodi_rpc.set_setting(setting, value):
            _log(f"{setting}: {value}")
        else:
            _log(f"nie udało się ustawić {setting}: {value}")


def run_recipe(cfg: Config, build: dict, include_custom: bool = True) -> tuple[list[str], list[str]]:
    """Wykonuje przepis builda (wraz z Moimi repozytoriami użytkownika). Zwraca (zainstalowane, błędy)."""
    repos = [r for r in build.get("repositories", []) if isinstance(r, dict)]
    addons = [str(a) for a in build.get("addons", []) if str(a).strip()]
    optional_addons = [str(a) for a in build.get("optional_addons", []) if str(a).strip()]
    if include_custom:
        from resources.libs import custom_repos

        repos.extend(custom_repos.custom_repos_as_recipe_entries(cfg))
        for cid in custom_repos.get_custom_addon_ids(cfg):
            if cid not in addons and cid not in optional_addons:
                addons.append(cid)

    skin_id = str(build.get("skin", "")).strip()
    if skin_id and skin_id not in addons and skin_id != "skin.estuary":
        addons.insert(0, skin_id)

    all_to_install = list(dict.fromkeys(addons + optional_addons))
    optional_set = set(optional_addons)

    _log(f"start: {len(repos)} repozytoriów, dodatki {all_to_install}, skórka {skin_id}")
    # Przy trybie "tylko oficjalne" Kodi bierze zależności z repo Kodi nawet w starszej wersji,
    # niż wymaga dodatek (np. Arctic Fuse 3 -> script.skinvariables) - wtedy instalacja się nie udaje.
    kodi_rpc.set_setting("addons.updatemode", ANY_REPOSITORY)
    progress = xbmcgui.DialogProgress()
    progress.create(cfg.addon_name, "Przygotowanie repozytoriów...")
    errors = install_repositories(cfg, repos, progress)
    missing = set(wait_until_available(addons, progress))
    known_now = known_addons()
    for opt_id in optional_addons:
        if not has_addon(opt_id) and opt_id not in known_now:
            missing.add(opt_id)
    installed: list[str] = []
    for i, addon_id in enumerate(all_to_install):
        if progress.iscanceled():
            errors.append("anulowano przez użytkownika")
            break
        progress.update(35 + int(60 * i / max(len(all_to_install), 1)), f"Instalacja dodatku: {addon_id}")
        if addon_id in missing:
            if addon_id not in optional_set:
                errors.append(f"{addon_id}: niedostępny w repozytoriach na tym urządzeniu")
            else:
                _log(f"{addon_id}: pominięto dodatek opcjonalny/platformowy (niedostępny na tym OS)")
            continue
        if install_addon(addon_id):
            installed.append(addon_id)
        elif addon_id not in optional_set:
            errors.append(f"{addon_id}: nie zainstalowano (brak w repozytoriach lub przekroczono czas)")
    progress.close()
    if skin_id and skin_id != "skin.estuary" and not apply_skin(skin_id):
        errors.append(f"{skin_id}: nie udało się ustawić skórki")
    apply_language(build)
    logger.write_wizlog(cfg, f"Przepis builda: zainstalowano {installed}, błędy: {errors}")
    return installed, errors
