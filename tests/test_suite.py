#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Testy jednostkowe dla generatora repozytorium oraz modułów Wizarda Kodi 21."""

import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import types
import unittest
import zipfile
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parent.parent
WIZARD_ROOT = ROOT / "plugin.program.mojwizard"


def install_kodi_mocks(home_dir: Path) -> dict:
    """Instaluje lekkie mocki modułów xbmc* do testów poza środowiskiem Kodi."""
    state = {
        "rpc_calls": [],
        "rpc_settings": {
            "filecache.buffermode": 4,
            "filecache.memorysize": 20,
            "filecache.readfactor": 400,
            "filecache.chunksize": 131072,
            "debug.showloginfo": False,
            "addons.unknownsources": False,
        },
        "addon_settings": {
            "auto_check_build": "true",
            "custom_base_url": "",
            "installed_build_name": "",
            "installed_build_version": "",
            "autoclean_enabled": "false",
            "autoclean_freq": "2",
            "autoclean_cache": "true",
            "autoclean_packages": "true",
            "autoclean_thumbs": "false",
            "thumbs_max_age_days": "2",
            "autoclean_last_run": "0",
            "backup_path": "special://home/backups/",
            "keep_sources": "true",
            "keep_favourites": "true",
            "keep_keymaps": "true",
            "keep_advancedsettings": "true",
            "saved_addons": "script.trakt",
            "backup_retention": "1",
            "autobackup_enabled": "false",
            "autobackup_freq": "0",
            "autobackup_last_run": "0",
            "convert_special_on_export": "true",
            "monitor_log_errors": "false",
        },
        "notifications": [],
        "builtins": [],
        "directory_items": [],
        "remote_files": {},
    }

    xbmc = sys.modules.get("xbmc") or types.ModuleType("xbmc")
    xbmc.LOGINFO = 1
    xbmc.LOGERROR = 3
    xbmc.log = lambda msg, level=1: None
    xbmc.sleep = lambda ms: None
    xbmc.getInfoLabel = lambda key: state.get("build_version", "21.1") if "BuildVersion" in key else "2048 MB"
    xbmc.getCondVisibility = lambda cond: state.get("platform_cond") == cond
    xbmc.getIPAddress = lambda: "192.168.0.109"
    xbmc.getSkinDir = lambda: "skin.estuary"
    xbmc.executebuiltin = lambda cmd: state["builtins"].append(cmd)

    def execute_jsonrpc(raw: str) -> str:
        req = json.loads(raw)
        state["rpc_calls"].append(req)
        method = req.get("method")
        params = req.get("params", {})
        if method == "Settings.GetSettingValue":
            val = state["rpc_settings"].get(params.get("setting"))
            return json.dumps({"jsonrpc": "2.0", "id": 1, "result": {"value": val}})
        if method == "Settings.SetSettingValue":
            state["rpc_settings"][params["setting"]] = params["value"]
            return json.dumps({"jsonrpc": "2.0", "id": 1, "result": True})
        if method == "Addons.GetAddons":
            return json.dumps({"jsonrpc": "2.0", "id": 1, "result": {"addons": []}})
        if method == "Addons.SetAddonEnabled":
            return json.dumps({"jsonrpc": "2.0", "id": 1, "result": "OK"})
        return json.dumps({"jsonrpc": "2.0", "id": 1, "result": {}})

    xbmc.executeJSONRPC = execute_jsonrpc

    class DummyMonitor:
        def waitForAbort(self, sec):
            return False

    xbmc.Monitor = DummyMonitor

    xbmcvfs = sys.modules.get("xbmcvfs") or types.ModuleType("xbmcvfs")
    mapping = {
        "special://home/addons": str(home_dir / "addons"),
        "special://home/backups/": str(home_dir / "backups"),
        "special://home": str(home_dir),
        "special://userdata": str(home_dir / "userdata"),
        "special://database": str(home_dir / "userdata" / "Database"),
        "special://thumbnails": str(home_dir / "userdata" / "Thumbnails"),
        "special://temp": str(home_dir / "temp"),
        "special://logpath": str(home_dir / "temp"),
        "special://profile/addon_data/plugin.program.mojwizard": str(
            home_dir / "userdata" / "addon_data" / "plugin.program.mojwizard"
        ),
    }

    def translate_path(path: str) -> str:
        for prefix, target in sorted(mapping.items(), key=lambda kv: len(kv[0]), reverse=True):
            if path.startswith(prefix):
                rest = path[len(prefix) :].lstrip("/")
                return str(Path(target) / rest) if rest else target
        return path

    xbmcvfs.translatePath = translate_path

    def vfs_copy(src: str, dst: str) -> bool:
        if dst.startswith("smb://"):
            state["remote_files"][dst] = Path(src).read_bytes()
            return True
        if src.startswith("smb://"):
            data = state["remote_files"].get(src)
            if data is None:
                return False
            Path(dst).write_bytes(data)
            return True
        shutil.copy2(src, dst)
        return True

    def vfs_listdir(uri: str):
        prefix = uri.rstrip("/") + "/"
        files = [k[len(prefix) :] for k in state["remote_files"] if k.startswith(prefix)]
        return ([], files)

    def vfs_delete(uri: str) -> bool:
        return state["remote_files"].pop(uri, None) is not None

    xbmcvfs.copy = vfs_copy
    xbmcvfs.listdir = vfs_listdir
    xbmcvfs.delete = vfs_delete

    xbmcaddon = sys.modules.get("xbmcaddon") or types.ModuleType("xbmcaddon")

    class DummyAddon:
        def getAddonInfo(self, key: str) -> str:
            info = {
                "id": "plugin.program.mojwizard",
                "name": "Mój Wizard Kodi 21",
                "version": "1.0.0",
                "path": str(WIZARD_ROOT),
                "profile": "special://profile/addon_data/plugin.program.mojwizard",
                "icon": str(WIZARD_ROOT / "icon.png"),
                "fanart": str(WIZARD_ROOT / "fanart.jpg"),
            }
            return info.get(key, "")

        def getSetting(self, key: str) -> str:
            return state["addon_settings"].get(key, "")

        def setSetting(self, key: str, value: str) -> None:
            state["addon_settings"][key] = str(value)

        def openSettings(self) -> None:
            pass

    xbmcaddon.Addon = DummyAddon

    xbmcgui = sys.modules.get("xbmcgui") or types.ModuleType("xbmcgui")
    xbmcgui.NOTIFICATION_INFO = "info"
    xbmcgui.NOTIFICATION_WARNING = "warning"
    xbmcgui.NOTIFICATION_ERROR = "error"

    class DummyListItem:
        def __init__(self, label="", offscreen=True):
            self.label = label
            self.art = {}
            self.label2 = ""

        def setArt(self, art):
            self.art = art

        def setLabel2(self, text):
            self.label2 = text

    class DummyProgress:
        def create(self, heading, message=""):
            pass

        def update(self, pct, message=""):
            pass

        def close(self):
            pass

        def iscanceled(self):
            return False

    class DummyDialog:
        def notification(self, title, msg, icon="info", time_ms=3500):
            state["notifications"].append((title, msg))

        def ok(self, title, msg):
            return True

        def yesno(self, title, msg, yeslabel="Tak", nolabel="Nie"):
            return True

        def textviewer(self, title, msg):
            pass

        def select(self, title, items):
            return 0

    xbmcgui.ListItem = DummyListItem
    xbmcgui.DialogProgress = DummyProgress
    xbmcgui.Dialog = DummyDialog

    xbmcplugin = sys.modules.get("xbmcplugin") or types.ModuleType("xbmcplugin")
    xbmcplugin.addDirectoryItem = lambda handle, url, listitem, isFolder=False: state["directory_items"].append(
        (url, listitem.label, isFolder)
    )
    xbmcplugin.endOfDirectory = lambda handle, succeeded=True, cacheToDisc=False: None

    sys.modules["xbmc"] = xbmc
    sys.modules["xbmcvfs"] = xbmcvfs
    sys.modules["xbmcaddon"] = xbmcaddon
    sys.modules["xbmcgui"] = xbmcgui
    sys.modules["xbmcplugin"] = xbmcplugin

    if str(WIZARD_ROOT) not in sys.path:
        sys.path.insert(0, str(WIZARD_ROOT))
    return state


class RepoBuildTests(unittest.TestCase):
    def test_build_repo_generates_valid_outputs(self):
        import build_repo

        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            shutil.copytree(ROOT / "repository.mojekodi", tmp_root / "repository.mojekodi")
            shutil.copytree(ROOT / "plugin.program.mojwizard", tmp_root / "plugin.program.mojwizard")
            shutil.copytree(ROOT / "presets", tmp_root / "presets")
            shutil.copy2(ROOT / "repo_config.json", tmp_root / "repo_config.json")

            items = build_repo.build_repository(tmp_root, base_url_override="https://demo.github.io/kodi")
            self.assertEqual(len(items), 2)

            docs = tmp_root / "docs"
            addons_xml = docs / "addons.xml"
            self.assertTrue(addons_xml.exists())
            parsed = ET.fromstring(addons_xml.read_text(encoding="utf-8"))
            ids = {el.attrib["id"] for el in parsed.findall("addon")}
            self.assertEqual(ids, {"repository.mojekodi", "plugin.program.mojwizard"})

            expected_sha = hashlib.sha256(addons_xml.read_bytes()).hexdigest()
            self.assertEqual((docs / "addons.xml.sha256").read_text(encoding="utf-8"), expected_sha)

            wiz_zip = docs / "plugin.program.mojwizard" / "plugin.program.mojwizard-1.3.4.zip"
            self.assertTrue(wiz_zip.exists())
            self.assertTrue((docs / "plugin.program.mojwizard-1.3.4.zip").exists())
            sub_idx = (docs / "plugin.program.mojwizard" / "index.html").read_text(encoding="utf-8")
            self.assertIn('<a href="plugin.program.mojwizard-1.3.4.zip">plugin.program.mojwizard-1.3.4.zip</a>', sub_idx)
            repo_sub_idx = (docs / "repository.mojekodi" / "index.html").read_text(encoding="utf-8")
            self.assertIn('<a href="repository.mojekodi-1.0.4.zip">repository.mojekodi-1.0.4.zip</a>', repo_sub_idx)
            zip_sha = hashlib.sha256(wiz_zip.read_bytes()).hexdigest()
            sidecar = (docs / "plugin.program.mojwizard" / "plugin.program.mojwizard-1.3.4.zip.sha256").read_text(
                encoding="utf-8"
            )
            self.assertTrue(sidecar.startswith(zip_sha))
            self.assertTrue((docs / "presets" / "cmkodi_pl.zip").exists())
            self.assertTrue((docs / "presets" / "cmkodi_pl.zip.sha256").exists())

            # Sprawdź czy adres bazowy został zaktualizowany w obu miejscach
            repo_xml = (tmp_root / "repository.mojekodi" / "addon.xml").read_text(encoding="utf-8")
            self.assertIn("https://demo.github.io/kodi/repo/addons.xml</info>", repo_xml)
            self.assertIn("https://demo.github.io/kodi/repo/addons.xml.md5</checksum>", repo_xml)
            self.assertIn("https://demo.github.io/kodi/repo/</datadir>", repo_xml)

            # Dane repozytorium w nielinkowanym docs/repo/ (obejście g_directoryCache w Kodi)
            repo_data = docs / "repo"
            self.assertEqual(
                (repo_data / "addons.xml.md5").read_text(encoding="utf-8"),
                (docs / "addons.xml.md5").read_text(encoding="utf-8"),
            )
            self.assertTrue((repo_data / "plugin.program.mojwizard" / "plugin.program.mojwizard-1.3.4.zip").exists())
            self.assertTrue((repo_data / "repository.mojekodi" / "icon.png").exists())
            self.assertFalse((repo_data / "index.html").exists())
            root_idx = (docs / "index.html").read_text(encoding="utf-8")
            self.assertNotIn('href="repo/"', root_idx)
            self.assertIn('<a href="addons.xml.md5">addons.xml.md5</a>', root_idx)
            uservar_txt = (tmp_root / "plugin.program.mojwizard" / "uservar.py").read_text(encoding="utf-8")
            self.assertIn('BASE_URL = "https://demo.github.io/kodi"', uservar_txt)


class WizardLogicTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        for sub in (
            "addons/packages",
            "userdata/addon_data/script.trakt",
            "userdata/Database",
            "userdata/Thumbnails/a",
            "userdata/keymaps",
            "temp",
        ):
            (self.home / sub).mkdir(parents=True, exist_ok=True)
        self.state = install_kodi_mocks(self.home)

    def tearDown(self):
        self.tmp.cleanup()

    def test_version_comparison(self):
        from resources.libs import builds

        self.assertTrue(builds.is_newer_version("1.0.10", "1.0.2"))
        self.assertFalse(builds.is_newer_version("1.0.2", "1.0.10"))
        self.assertFalse(builds.is_newer_version("1.0.0", "1.0.0"))

    def test_recipe_build_repositories_addons_and_skin(self):
        from resources.libs import downloader, recipe
        from resources.libs.config import Config

        # Najnowszy ZIP repozytorium wybierany ze strony indeksu (wersje porównywane liczbowo)
        page = '<a href="repository.x-3.9.zip">a</a> <a href="repository.x-3.10.zip">b</a>'
        orig_fetch = downloader.fetch_text
        downloader.fetch_text = lambda url, timeout=12: page
        try:
            url = recipe.resolve_repo_url(
                {"id": "repository.x", "url": "https://e.x/old.zip", "index": "https://e.x/r/",
                 "match": r"repository\.x-[0-9.]+\.zip"}
            )
        finally:
            downloader.fetch_text = orig_fetch
        self.assertEqual(url, "https://e.x/r/repository.x-3.10.zip")
        self.assertEqual(recipe.resolve_repo_url({"url": "https://e.x/a.zip"}), "https://e.x/a.zip")

        # Przebieg przepisu: repozytoria, dodatki (skórka pierwsza), ustawienie skórki, raport błędów
        calls = {"repos": None, "addons": [], "skin": None}
        orig = (recipe.install_repositories, recipe.install_addon, recipe.apply_skin, recipe.wait_until_available)
        recipe.install_repositories = lambda cfg, repos, progress: calls.__setitem__("repos", repos) or []
        recipe.wait_until_available = lambda ids, progress, timeout_s=0: ["missing.addon"]
        recipe.install_addon = lambda addon_id, timeout_s=0: calls["addons"].append(addon_id) or addon_id != "bad.addon"
        recipe.apply_skin = lambda skin_id: calls.__setitem__("skin", skin_id) or True
        try:
            installed, errors = recipe.run_recipe(
                Config(),
                {"skin": "skin.arctic.fuse.3", "repositories": [{"id": "repository.x", "url": "u"}],
                 "addons": ["plugin.video.fanfilm", "bad.addon", "missing.addon"]},
            )
        finally:
            (recipe.install_repositories, recipe.install_addon, recipe.apply_skin,
             recipe.wait_until_available) = orig
        self.assertEqual(calls["addons"], ["skin.arctic.fuse.3", "plugin.video.fanfilm", "bad.addon"])
        self.assertEqual(installed, ["skin.arctic.fuse.3", "plugin.video.fanfilm"])
        self.assertEqual(len(errors), 2)
        self.assertIn("missing.addon", errors[1] if "missing" in errors[1] else errors[0])
        self.assertTrue(any("bad.addon" in e for e in errors))
        self.assertNotIn("missing.addon", calls["addons"])  # niewidocznego nie instalujemy
        self.assertEqual(calls["skin"], "skin.arctic.fuse.3")
        self.assertEqual(calls["repos"][0]["id"], "repository.x")

        # Manifest w repo ma poprawny build z przepisem
        manifest = json.loads((ROOT / "docs" / "manifests" / "builds.json").read_text(encoding="utf-8"))
        af3 = next(b for b in manifest["builds"] if b["id"] == "przemo_af3")
        self.assertEqual(af3["skin"], "skin.arctic.zephyr.mod")
        self.assertIn("plugin.video.netflix", af3["addons"])
        self.assertTrue(all(r["id"].startswith("repository.") for r in af3["repositories"]))

        # Obejście case-sensitive has_addon przez JSON-RPC (np. plugin.video.TVP.pl / cdaplMB)
        import xbmc
        orig_cond = xbmc.getCondVisibility
        orig_rpc = xbmc.executeJSONRPC
        xbmc.getCondVisibility = lambda expr: False
        xbmc.executeJSONRPC = lambda raw: json.dumps({
            "jsonrpc": "2.0", "id": 1,
            "result": {"addon": {"addonid": "plugin.video.TVP.pl", "installed": True, "enabled": True}},
        }) if "plugin.video.TVP.pl" in raw else json.dumps({"jsonrpc": "2.0", "id": 1, "error": {"code": -32602}})
        try:
            self.assertTrue(recipe.has_addon("plugin.video.TVP.pl"))
            self.assertFalse(recipe.has_addon("plugin.video.nie_istnieje"))

            # apply_skin ponawia próbę, jeśli po pierwszej skórka wróciła na poprzednią
            skin_attempts = {"set": 0, "clicks": 0}
            xbmc.getCondVisibility = lambda expr: expr in (
                "System.HasAddon(skin.arctic.fuse.3)",
                "Window.IsActive(yesnodialog)",
            )
            orig_skin_dir = xbmc.getSkinDir
            xbmc.getSkinDir = lambda: "skin.arctic.fuse.3" if skin_attempts["set"] >= 2 else "skin.estuary"
            orig_eb = xbmc.executebuiltin
            xbmc.executebuiltin = lambda cmd: skin_attempts.__setitem__(
                "clicks", skin_attempts["clicks"] + (1 if "SendClick" in cmd else 0)
            )

            def fake_rpc_skin(raw):
                payload = json.loads(raw)
                method = payload.get("method")
                if method == "Settings.SetSettingValue" and payload["params"]["setting"] == "lookandfeel.skin":
                    skin_attempts["set"] += 1
                    return json.dumps({"jsonrpc": "2.0", "id": 1, "result": True})
                if method == "Settings.GetSettingValue":
                    val = "skin.arctic.fuse.3" if skin_attempts["set"] >= 2 else "skin.estuary"
                    return json.dumps({"jsonrpc": "2.0", "id": 1, "result": {"value": val}})
                return json.dumps({"jsonrpc": "2.0", "id": 1, "result": "OK"})

            xbmc.executeJSONRPC = fake_rpc_skin
            try:
                self.assertTrue(recipe.apply_skin("skin.arctic.fuse.3"))
                self.assertEqual(skin_attempts["set"], 2)
                self.assertGreaterEqual(skin_attempts["clicks"], 2)
            finally:
                xbmc.executebuiltin = orig_eb
                xbmc.getSkinDir = orig_skin_dir
        finally:
            xbmc.getCondVisibility = orig_cond
            xbmc.executeJSONRPC = orig_rpc

    def test_language_preset_sets_ui_audio_and_subtitles(self):
        from resources.libs import recipe
        import xbmc

        orig_cond = xbmc.getCondVisibility
        xbmc.getCondVisibility = lambda expr: expr == "System.HasAddon(resource.language.pl_pl)"
        try:
            recipe.apply_language({"language": "pl"})
        finally:
            xbmc.getCondVisibility = orig_cond
        self.assertEqual(self.state["rpc_settings"]["locale.language"], "resource.language.pl_pl")
        self.assertEqual(self.state["rpc_settings"]["locale.audiolanguage"], "Polish")
        self.assertEqual(self.state["rpc_settings"]["locale.subtitlelanguage"], "Polish")

    def test_language_preset_keeps_ui_when_pack_missing(self):
        from resources.libs import recipe
        import xbmc

        orig_cond = xbmc.getCondVisibility
        xbmc.getCondVisibility = lambda expr: False
        try:
            recipe.apply_language({"language": "pl"})
        finally:
            xbmc.getCondVisibility = orig_cond
        self.assertNotIn("locale.language", self.state["rpc_settings"])
        self.assertEqual(self.state["rpc_settings"]["locale.audiolanguage"], "Polish")
        self.assertEqual(self.state["rpc_settings"]["locale.subtitlelanguage"], "Polish")

    def test_unknown_language_does_not_touch_settings(self):
        from resources.libs import recipe

        recipe.apply_language({"language": "xx"})
        recipe.apply_language({})
        self.assertNotIn("locale.language", self.state["rpc_settings"])
        self.assertNotIn("locale.audiolanguage", self.state["rpc_settings"])

    def test_extractor_blocks_path_traversal(self):
        from resources.libs import extractor

        zip_path = self.home / "test.zip"
        with zipfile.ZipFile(zip_path, "w") as zf:
            zf.writestr("userdata/ok.txt", "safe")
            zf.writestr("../../outside.txt", "evil")
            zf.writestr("addons/plugin.program.mojwizard/skip.txt", "ignored")

        dest = self.home / "out"
        ok, count = extractor.extract_zip(
            zip_path,
            dest,
            excluded_prefixes=("addons/plugin.program.mojwizard",),
        )
        self.assertTrue(ok)
        self.assertEqual(count, 1)
        self.assertTrue((dest / "userdata" / "ok.txt").exists())
        self.assertFalse((self.home / "outside.txt").exists())
        self.assertFalse((dest / "addons" / "plugin.program.mojwizard" / "skip.txt").exists())

    def test_cache_settings_jsonrpc_and_cleanup(self):
        from resources.libs import cache_settings
        from resources.libs.config import Config

        cfg = Config()
        cfg.advanced_xml.write_text(
            "<advancedsettings><cache><memorysize>104857600</memorysize></cache><network><curlclienttimeout>15</curlclienttimeout></network></advancedsettings>",
            encoding="utf-8",
        )
        self.assertTrue(cache_settings.has_deprecated_cache_tag(cfg))
        ok = cache_settings.apply_filecache(cfg, buffermode=4, memorysize=64, readfactor=0, chunksize=131072)
        self.assertTrue(ok)
        self.assertEqual(self.state["rpc_settings"]["filecache.memorysize"], 64)
        self.assertEqual(self.state["rpc_settings"]["filecache.readfactor"], 0)

        self.assertTrue(cache_settings.remove_deprecated_cache_tag(cfg))
        self.assertFalse(cache_settings.has_deprecated_cache_tag(cfg))
        self.assertIn("curlclienttimeout", cfg.advanced_xml.read_text(encoding="utf-8"))

    def test_maintenance_dbs_and_thumbnails(self):
        from resources.libs import maintenance
        from resources.libs.config import Config

        cfg = Config()
        # Utwórz dwie wersje bazy i sprawdź dynamiczne wykrycie nowszej (Textures13.db)
        (cfg.database_dir / "Textures12.db").write_bytes(b"old")
        tex13 = cfg.database_dir / "Textures13.db"
        conn = sqlite3.connect(str(tex13))
        conn.execute("CREATE TABLE texture (id INTEGER PRIMARY KEY, cachedurl TEXT)")
        conn.execute("CREATE TABLE sizes (idtexture INTEGER, lastusetime TEXT)")
        conn.execute("INSERT INTO texture VALUES (1, 'a/old.jpg')")
        conn.execute("INSERT INTO sizes VALUES (1, '2020-01-01 00:00:00')")
        conn.execute("INSERT INTO texture VALUES (2, 'a/fresh.jpg')")
        conn.execute("INSERT INTO sizes VALUES (2, '2099-01-01 00:00:00')")
        conn.commit()
        conn.close()

        (cfg.thumbnails_dir / "a" / "old.jpg").write_bytes(b"12345")
        (cfg.thumbnails_dir / "a" / "fresh.jpg").write_bytes(b"67890")

        dbs = maintenance.find_latest_dbs(cfg.database_dir)
        self.assertEqual(dbs["Textures"].name, "Textures13.db")

        files_removed, _ = maintenance.clear_old_thumbnails(cfg, days=30, silent=True)
        self.assertEqual(files_removed, 1)
        self.assertFalse((cfg.thumbnails_dir / "a" / "old.jpg").exists())
        self.assertTrue((cfg.thumbnails_dir / "a" / "fresh.jpg").exists())

        # Sprawdź czyszczenie cache z zachowaniem kodi.log
        (cfg.temp_dir / "kodi.log").write_text("active log", encoding="utf-8")
        (cfg.temp_dir / "junk.tmp").write_bytes(b"0" * 100)
        freed = maintenance.clear_cache(cfg, silent=True)
        self.assertEqual(freed, 100)
        self.assertTrue((cfg.temp_dir / "kodi.log").exists())

    def test_savedata_roundtrip(self):
        from resources.libs import savedata
        from resources.libs.config import Config

        cfg = Config()
        cfg.sources_xml.write_text("<sources/>", encoding="utf-8")
        (cfg.keymaps_dir / "xiaomi.xml").write_text("<keymap/>", encoding="utf-8")
        (cfg.addon_data_dir / "script.trakt" / "settings.xml").write_text("<settings/>", encoding="utf-8")

        stash = savedata.export_savedata_temp(cfg)
        cfg.sources_xml.unlink()
        (cfg.keymaps_dir / "xiaomi.xml").unlink()
        (cfg.addon_data_dir / "script.trakt" / "settings.xml").unlink()

        savedata.restore_savedata_temp(cfg, stash)
        self.assertTrue(cfg.sources_xml.exists())
        self.assertTrue((cfg.keymaps_dir / "xiaomi.xml").exists())
        self.assertTrue((cfg.addon_data_dir / "script.trakt" / "settings.xml").exists())

    def test_logger_and_router_dispatch(self):
        from resources.libs import logger
        from resources.libs.config import Config
        import default

        cfg = Config()
        (cfg.log_dir / "kodi.log").write_text(
            "2026-12-02 12:00:00.000 T:1 INFO: ok\n"
            "2026-12-02 12:00:01.000 T:1 ERROR: Nie można otworzyć strumienia\n"
            "    Traceback detail\n",
            encoding="utf-8",
        )
        self.assertEqual(logger.count_kodi_errors(cfg), 1)
        default.dispatch(["plugin://plugin.program.mojwizard/", "1", ""])
        self.assertGreater(len(self.state["directory_items"]), 5)

    def test_backup_build_export_and_fresh_start(self):
        from resources.libs import backup, maintenance
        from resources.libs.config import Config

        cfg = Config()
        (cfg.addons_dir / "skin.nimbus").mkdir(parents=True, exist_ok=True)
        (cfg.addons_dir / "skin.nimbus" / "addon.xml").write_text("<addon/>", encoding="utf-8")
        (cfg.addons_dir / "plugin.program.mojwizard").mkdir(parents=True, exist_ok=True)
        (cfg.addons_dir / "repository.mojekodi").mkdir(parents=True, exist_ok=True)
        (cfg.addons_dir / "packages" / "junk.zip").write_bytes(b"zip")
        cfg.sources_xml.write_text("<sources/>", encoding="utf-8")
        (cfg.addon_data_dir / "script.trakt" / "settings.xml").write_text("<trakt/>", encoding="utf-8")
        (cfg.userdata / "guisettings.xml").write_text("<settings/>", encoding="utf-8")

        build_zip = backup.create_backup(cfg, mode="build_export")
        self.assertIsNotNone(build_zip)
        self.assertTrue(build_zip.exists())
        with zipfile.ZipFile(build_zip, "r") as zf:
            names = set(zf.namelist())
        self.assertIn("addons/skin.nimbus/addon.xml", names)
        self.assertIn("userdata/guisettings.xml", names)
        self.assertNotIn("addons/packages/junk.zip", names)
        self.assertNotIn("userdata/sources.xml", names)
        self.assertNotIn("userdata/addon_data/script.trakt/settings.xml", names)

        # Fresh start zachowuje własne repo/wizarda i Save Data, usuwając zbędne skórki/ustawienia
        self.assertTrue(maintenance.fresh_start(cfg, confirm=False, preserve_savedata=True))
        self.assertFalse((cfg.addons_dir / "skin.nimbus").exists())
        self.assertTrue((cfg.addons_dir / "repository.mojekodi").exists())
        self.assertTrue((cfg.addons_dir / "plugin.program.mojwizard").exists())
        self.assertTrue(cfg.sources_xml.exists())
        self.assertTrue((cfg.addon_data_dir / "script.trakt" / "settings.xml").exists())

    def test_universal_platform_kodi20_cache_and_portable_paths(self):
        from resources.libs import backup, cache_settings
        from resources.libs.config import Config

        cfg = Config()
        self.state["platform_cond"] = "System.Platform.Windows"
        self.assertEqual(cfg.detect_platform(), "windows")
        self.assertFalse(cfg.is_android())

        self.state["platform_cond"] = "System.Platform.Android"
        self.assertEqual(cfg.detect_platform(), "android")
        self.assertTrue(cfg.is_android())

        # Kodi 20 zapisuje bufor jako klasyczny <cache> w advancedsettings.xml
        self.state["build_version"] = "20.5"
        self.assertTrue(cache_settings.apply_filecache(cfg, buffermode=4, memorysize=64, readfactor=0, chunksize=131072))
        adv_txt = cfg.advanced_xml.read_text(encoding="utf-8")
        self.assertIn("<memorysize>67108864</memorysize>", adv_txt)
        self.assertIn("<buffermode>1</buffermode>", adv_txt)

        # Konwersja bezwzględnych ścieżek na special:// między urządzeniami
        xml_sample = cfg.userdata / "guisettings.xml"
        xml_sample.write_text(f"<path>{cfg.userdata}/Thumbnails/icon.png</path>", encoding="utf-8")
        changed = backup.convert_paths_to_special_dialog(cfg)
        self.assertEqual(changed, 1)
        self.assertEqual(xml_sample.read_text(encoding="utf-8"), "<path>special://userdata/Thumbnails/icon.png</path>")

    def test_remote_smb_backup_retention_redact_favourites_and_keymaps(self):
        from resources.libs import backup, favourites, keymaps, logger
        from resources.libs.config import Config

        cfg = Config()
        (cfg.userdata / "guisettings.xml").write_text("<settings/>", encoding="utf-8")

        # 1. Zapis na SMB + rotacja (retention=3 z ustawienia index 1)
        cfg.set_setting("backup_path", "smb://192.168.0.10/kodi-backups/")
        self.assertTrue(cfg.is_remote_backup())
        for i in range(4):
            # Symulacja kilku kopii pod różnymi nazwami na SMB
            self.state["remote_files"][f"smb://192.168.0.10/kodi-backups/kodi_userdata_2026120{i}_120000.zip"] = b"zip"
        pruned = backup.enforce_backup_retention(cfg)
        self.assertEqual(pruned, 1)
        self.assertEqual(len(self.state["remote_files"]), 3)
        self.assertIsNotNone(backup.create_backup(cfg, mode="auto", silent=True))
        self.assertEqual(len(self.state["remote_files"]), 3)

        # 2. Maskowanie haseł i tokenów w logach
        raw_log = (
            "smb://user:TajneHaslo@192.168.0.10/share "
            "<password>abc123</password> "
            "Authorization: Bearer super.jwt.token "
            "https://api.example.com/?api_key=sekret99"
        )
        redacted = logger.redact_sensitive_log(raw_log)
        self.assertNotIn("TajneHaslo", redacted)
        self.assertNotIn("abc123", redacted)
        self.assertNotIn("super.jwt.token", redacted)
        self.assertNotIn("sekret99", redacted)

        # 3. Menedżer Ulubionych (XML roundtrip z polskimi znakami)
        cfg.favourites_xml.write_text(
            '<?xml version="1.0" encoding="utf-8"?>'
            "<favourites>"
            '<favourite name="Pierwszy kanał">ActivateWindow(1)</favourite>'
            '<favourite name="Drugi film">ActivateWindow(2)</favourite>'
            "</favourites>",
            encoding="utf-8",
        )
        favs = favourites.load_favourites(cfg.favourites_xml)
        self.assertEqual(len(favs), 2)
        favs[0], favs[1] = favs[1], favs[0]
        favourites.save_favourites(cfg.favourites_xml, favs)
        reloaded = favourites.load_favourites(cfg.favourites_xml)
        self.assertEqual(reloaded[0].attrib["name"], "Drugi film")

        # 4. Keymap preset
        keymaps.apply_keymap_preset_dialog(cfg)
        self.assertTrue(keymaps.keymap_path(cfg).exists())
        self.assertIn("Action(reloadkeymaps)", self.state["builtins"])

    def test_custom_repos_and_preset_bundle(self):
        from resources.libs import custom_repos
        from resources.libs.config import Config

        cfg = Config()
        cfg.set_setting("custom_repos", "https://example.com/repo1.zip, https://example.com/repo2.zip")
        cfg.set_setting("custom_addons", "plugin.video.demo1, plugin.video.demo2")

        urls = custom_repos.get_custom_repo_urls(cfg)
        addons = custom_repos.get_custom_addon_ids(cfg)
        self.assertEqual(urls, ["https://example.com/repo1.zip", "https://example.com/repo2.zip"])
        self.assertEqual(addons, ["plugin.video.demo1", "plugin.video.demo2"])

        entries = custom_repos.custom_repos_as_recipe_entries(cfg)
        self.assertEqual(len(entries), 2)
        self.assertTrue(entries[0]["detect_id"])

        preset_zip = ROOT / "docs" / "presets" / "cmkodi_pl.zip"
        self.assertTrue(preset_zip.exists())
        with zipfile.ZipFile(preset_zip, "r") as zf:
            names = set(zf.namelist())
        self.assertIn("userdata/addon_data/plugin.video.themoviedb.helper/players/disney_pl.json", names)
        self.assertIn("userdata/addon_data/plugin.video.themoviedb.helper/players/max_pl.json", names)
        self.assertIn("userdata/addon_data/plugin.video.themoviedb.helper/players/playerpl.json", names)
        self.assertIn("userdata/addon_data/script.skinvariables/nodes/skin.arctic.fuse.3/skinvariables-shortcut-hubs.json", names)


if __name__ == "__main__":
    unittest.main()
