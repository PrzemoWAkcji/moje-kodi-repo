# -*- coding: utf-8 -*-
"""Serwis startowy Wizarda: auto-czyszczenie, auto-kopia, aktualizacje builda i monitor błędów."""

from __future__ import annotations

import xbmc

from resources.libs import backup, builds, logger, maintenance
from resources.libs.config import Config


def main() -> None:
    monitor = xbmc.Monitor()
    # Krótkie opóźnienie po starcie, aby sieć i zasoby zdążyły wstać
    if monitor.waitForAbort(4):
        return

    cfg = Config()
    try:
        maintenance.run_autoclean_if_due(cfg)
    except Exception as exc:
        logger.write_wizlog(cfg, f"Błąd auto-czyszczenia przy starcie: {exc}", "ERROR")

    try:
        backup.run_autobackup_if_due(cfg)
    except Exception as exc:
        logger.write_wizlog(cfg, f"Błąd automatycznej kopii przy starcie: {exc}", "ERROR")

    try:
        builds.check_build_update_startup(cfg)
    except Exception as exc:
        logger.write_wizlog(cfg, f"Błąd sprawdzania aktualizacji builda: {exc}", "ERROR")

    # Opcjonalny monitor nowych błędów w kodi.log (inspirowany script.logviewer)
    last_error_count = logger.count_kodi_errors(cfg)
    while not monitor.waitForAbort(60):
        if not cfg.get_bool("monitor_log_errors"):
            continue
        current_count = logger.count_kodi_errors(cfg)
        if current_count > last_error_count:
            diff = current_count - last_error_count
            logger.notify(cfg.addon_name, f"Wykryto nowe błędy w kodi.log (+{diff})")
        last_error_count = current_count


if __name__ == "__main__":
    main()
