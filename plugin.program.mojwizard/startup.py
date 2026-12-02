# -*- coding: utf-8 -*-
"""Serwis startowy Wizarda uruchamiany przy starcie Kodi."""

import xbmc

from resources.libs import builds, logger, maintenance
from resources.libs.config import Config


def main() -> None:
    monitor = xbmc.Monitor()
    # Krótkie opóźnienie po starcie, aby sieć na Android TV zdążyła wstać
    if monitor.waitForAbort(4):
        return

    cfg = Config()
    try:
        maintenance.run_autoclean_if_due(cfg)
    except Exception as exc:
        logger.write_wizlog(cfg, f"Błąd auto-czyszczenia przy starcie: {exc}", "ERROR")

    try:
        builds.check_build_update_startup(cfg)
    except Exception as exc:
        logger.write_wizlog(cfg, f"Błąd sprawdzania aktualizacji builda: {exc}", "ERROR")


if __name__ == "__main__":
    main()
