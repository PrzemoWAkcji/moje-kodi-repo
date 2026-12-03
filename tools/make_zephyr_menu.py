#!/usr/bin/env python3
# Użycie: python3 tools/make_zephyr_menu.py presets/zephyr_pl
"""Generuje menu Skin Shortcuts dla Arctic Zephyr Reloaded (preset zephyr_pl)."""
import json, sys
from pathlib import Path
from xml.sax.saxutils import escape

out = Path(sys.argv[1]) / "userdata/addon_data/script.skinshortcuts"
out.mkdir(parents=True, exist_ok=True)
TH = "plugin://plugin.video.themoviedb.helper/?"
ICON = "special://skin/extras/icons/"

def vid(path):  # otwarcie katalogu wtyczki w oknie Wideo
    return f'ActivateWindow(Videos,"{path}",return)'

# (labelID, etykieta, ikona, akcja, [(etykieta, akcja)], widget(path, typ, nazwa) | None)
MENU = [
    ("filmy", "Filmy", "film.png", vid(TH + "info=dir_movie"), [
        ("Szukaj filmu", vid(TH + "info=dir_search&tmdb_type=movie")),
        ("Popularne", vid(TH + "info=popular&tmdb_type=movie")),
        ("Na czasie", vid(TH + "info=trending_week&tmdb_type=movie")),
        ("Najwyżej oceniane", vid(TH + "info=top_rated&tmdb_type=movie")),
        ("Netflix", vid("plugin://plugin.video.netflix/")),
        ("Disney+", vid("plugin://slyguy.disney.plus/")),
        ("Max", vid("plugin://slyguy.max/")),
        ("Player", vid("plugin://plugin.video.playermb/")),
        ("Polsat Box Go", vid("plugin://plugin.video.pgobox/")),
        ("CDA", vid("plugin://plugin.video.cdaplMB/")),
        ("Canal+", vid("plugin://plugin.video.canalplusvod/")),
        ("VOD.pl", vid("plugin://plugin.video.vod_pl/")),
        ("Ninateka", vid("plugin://plugin.video.ninateka/")),
    ], (TH + "info=popular&tmdb_type=movie", "movies", "Popularne filmy")),
    ("seriale", "Seriale", "tv.png", vid(TH + "info=dir_tv"), [
        ("Szukaj serialu", vid(TH + "info=dir_search&tmdb_type=tv")),
        ("Popularne", vid(TH + "info=popular&tmdb_type=tv")),
        ("Na czasie", vid(TH + "info=trending_week&tmdb_type=tv")),
        ("Najwyżej oceniane", vid(TH + "info=top_rated&tmdb_type=tv")),
        ("Netflix", vid("plugin://plugin.video.netflix/")),
        ("Max", vid("plugin://slyguy.max/")),
        ("Player", vid("plugin://plugin.video.playermb/")),
        ("TVP VOD", vid("plugin://plugin.video.TVP.pl/")),
    ], (TH + "info=trending_week&tmdb_type=tv", "tvshows", "Seriale na czasie")),
    ("tvnazywo", "TV", "livetv.png", vid("plugin://plugin.video.tvpgo/"), [
        ("Kanały IPTV", "ActivateWindow(TVChannels)"),
        ("Przewodnik TV (EPG)", "ActivateWindow(TVGuide)"),
        ("m-TVGuide", "RunScript(script.mtvguide)"),
        ("TVP GO", vid("plugin://plugin.video.tvpgo/")),
        ("Polsat Box Go", vid("plugin://plugin.video.pgobox/")),
        ("Player (TVN)", vid("plugin://plugin.video.playermb/")),
    ], None),
    ("sport", "Sport", "livetv.png", vid("plugin://plugin.video.ekstraklasa/"), [
        ("Ekstraklasa", vid("plugin://plugin.video.ekstraklasa/")),
        ("Kanał Sportowy", vid("plugin://plugin.video.kpl.ksportowy/")),
        ("Polsat Box Go", vid("plugin://plugin.video.pgobox/")),
        ("TVP GO (TVP Sport)", vid("plugin://plugin.video.tvpgo/")),
    ], None),
    ("bajki", "Bajki", "film.png", vid(TH + "info=discover&tmdb_type=movie&with_genres=16&with_id=True"), [
        ("Filmy animowane", vid(TH + "info=discover&tmdb_type=movie&with_genres=16&with_id=True")),
        ("Filmy familijne", vid(TH + "info=discover&tmdb_type=movie&with_genres=10751&with_id=True")),
        ("Seriale dla dzieci", vid(TH + "info=discover&tmdb_type=tv&with_genres=10762&with_id=True")),
        ("Disney+", vid("plugin://slyguy.disney.plus/")),
    ], (TH + "info=discover&tmdb_type=movie&with_genres=16&with_id=True", "movies", "Filmy animowane")),
    ("radio", "Radio", "songs.png", 'ActivateWindow(Music,"plugin://plugin.audio.radiobrowser/",return)', [], None),
    ("dodatki", "Dodatki", "addons.png", "ActivateWindow(Videos,Addons,return)", [
        ("Dodatki wideo", "ActivateWindow(Videos,Addons,return)"),
        ("Dodatki muzyczne", "ActivateWindow(Music,Addons,return)"),
        ("Programy", "ActivateWindow(Programs,Addons,return)"),
        ("Instaluj / aktualizuj dodatki", "ActivateWindow(AddonBrowser)"),
    ], None),
    ("wizard", "Wizard", "addons.png", "RunAddon(plugin.program.mojwizard)", [], None),
    ("settings", "Ustawienia", "settings.png", "ActivateWindow(Settings)", [], None),
    ("power", "Zasilanie", "power.png", "ActivateWindow(shutdownmenu)", [], None),
]

def shortcut(label, action, icon, label_id=None, default_id=None):
    parts = ["    <shortcut>", f"        <label>{escape(label)}</label>", "        <label2>Build Przemka</label2>"]
    if default_id:
        parts.append(f"        <defaultID>{default_id}</defaultID>")
    parts += [f"        <icon>{ICON}{icon}</icon>", "        <thumb />", f"        <action>{escape(action)}</action>", "    </shortcut>"]
    return "\n".join(parts)

def write(name, items):
    xml = "<?xml version='1.0' encoding='UTF-8'?>\n<shortcuts>\n" + "\n".join(items) + "\n</shortcuts>\n"
    (out / f"{name}.DATA.xml").write_text(xml, encoding="utf-8")

write("mainmenu", [shortcut(l, a, i, default_id=lid) for lid, l, i, a, _, _ in MENU])
props = []
for lid, l, i, a, sub, widget in MENU:
    write(lid, [shortcut(sl, sa, i) for sl, sa in sub])
    if widget:
        path, wtype, wname = widget
        props += [["mainmenu", lid, "widget", "Addon"], ["mainmenu", lid, "widgetName", wname],
                  ["mainmenu", lid, "widgetType", wtype], ["mainmenu", lid, "widgetTarget", "videos"],
                  ["mainmenu", lid, "widgetPath", path]]
(out / "skin.arctic.zephyr.mod.properties").write_text(json.dumps(props, ensure_ascii=False, indent=4), encoding="utf-8")
print(sorted(p.name for p in out.iterdir()))
