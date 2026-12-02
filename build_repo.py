#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generator repozytorium Kodi 21 (Omega) pod GitHub Pages.

Pakuje wtyczki z repo_config.json do plików ZIP, generuje sumy SHA-256/MD5,
zbiorczy plik addons.xml oraz stronę index.html (przyjazną dla indeksera Kodi).
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
from pathlib import Path
import re
import shutil
from xml.etree import ElementTree as ET
import zipfile

EXCLUDE_DIR_NAMES = {"__pycache__", ".git", ".github", ".vscode", ".idea"}
EXCLUDE_FILE_SUFFIXES = {".pyc", ".pyo", ".pyd", ".DS_Store"}


# Dane repozytorium (addons.xml, sumy, paczki dla Kodi) w osobnym, nielinkowanym katalogu.
# Kodi zapamiętuje listing katalogu przeglądanego w Menedżerze plików (g_directoryCache)
# i potem CFile::Open odrzuca pliki z tego katalogu bez łączenia się z serwerem
# ("CRepository: failed read .../addons.xml.md5" -> "Nieudane połączenie z repozytorium").
# Repozytoria w katalogu głównym domeny (np. repo.polishteam.one) tego problemu nie mają,
# a na GitHub Pages repo leży w podkatalogu - dlatego dane trzymamy poza przeglądanym katalogiem.
REPO_SUBDIR = "repo"


def sync_base_url(root: Path, base_url: str) -> None:
    """Aktualizuje bazowy URL GitHub Pages w addon.xml repozytorium i uservar.py Wizarda."""
    clean_url = base_url.strip().rstrip("/")
    repo_url = f"{clean_url}/{REPO_SUBDIR}"

    repo_xml = root / "repository.mojekodi" / "addon.xml"
    if repo_xml.exists():
        text = repo_xml.read_text(encoding="utf-8")
        text = re.sub(
            r"(<info[^>]*>)https?://[^<]+(/addons\.xml</info>)",
            rf"\g<1>{repo_url}\g<2>",
            text,
        )
        text = re.sub(
            r"(<checksum[^>]*>)https?://[^<]+(/addons\.xml\.(?:md5|sha256)</checksum>)",
            rf"\g<1>{repo_url}\g<2>",
            text,
        )
        text = re.sub(
            r"(<datadir[^>]*>)https?://[^<]+/(</datadir>)",
            rf"\g<1>{repo_url}/\g<2>",
            text,
        )
        text = re.sub(
            r"(<artdir[^>]*>)https?://[^<]+/(</artdir>)",
            rf"\g<1>{repo_url}/\g<2>",
            text,
        )
        repo_xml.write_text(text, encoding="utf-8")

    uservar_py = root / "plugin.program.mojwizard" / "uservar.py"
    if uservar_py.exists():
        text = uservar_py.read_text(encoding="utf-8")
        text = re.sub(
            r'^BASE_URL\s*=\s*"[^"]*"',
            f'BASE_URL = "{clean_url}"',
            text,
            flags=re.MULTILINE,
        )
        uservar_py.write_text(text, encoding="utf-8")


def should_exclude(rel_path: Path) -> bool:
    if any(part in EXCLUDE_DIR_NAMES for part in rel_path.parts):
        return True
    if rel_path.name.startswith("."):
        return True
    return rel_path.suffix in EXCLUDE_FILE_SUFFIXES


def build_addon_zip(addon_dir: Path, out_dir: Path) -> dict[str, str]:
    """Pakuje pojedynczy dodatek i zwraca jego metadane do addons.xml oraz index.html."""
    addon_xml_path = addon_dir / "addon.xml"
    if not addon_xml_path.exists():
        raise FileNotFoundError(f"Brak pliku addon.xml w {addon_dir}")

    xml_text = addon_xml_path.read_text(encoding="utf-8").strip()
    xml_body = re.sub(r"<\?xml[^>]*\?>", "", xml_text, count=1).strip()
    root_el = ET.fromstring(xml_body)
    addon_id = root_el.attrib["id"]
    addon_name = root_el.attrib.get("name", addon_id)
    version = root_el.attrib["version"]

    target_dir = out_dir / addon_id
    target_dir.mkdir(parents=True, exist_ok=True)
    zip_name = f"{addon_id}-{version}.zip"
    zip_path = target_dir / zip_name

    # Czyścimy starsze archiwa tego dodatku w katalogu wyjściowym
    for old in target_dir.glob(f"{addon_id}-*.zip*"):
        old.unlink(missing_ok=True)

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in sorted(addon_dir.rglob("*")):
            if not file_path.is_file():
                continue
            rel = file_path.relative_to(addon_dir)
            if should_exclude(rel):
                continue
            arcname = f"{addon_id}/{rel.as_posix()}"
            zf.write(file_path, arcname)

    zip_bytes = zip_path.read_bytes()
    sha256_hex = hashlib.sha256(zip_bytes).hexdigest()
    (target_dir / f"{zip_name}.sha256").write_text(f"{sha256_hex}  {zip_name}\n", encoding="utf-8")

    # Kopia ZIP w katalogu głównym repo (wygodna bezpośrednia instalacja w Kodi)
    for old_root in out_dir.glob(f"{addon_id}-*.zip"):
        old_root.unlink(missing_ok=True)
    shutil.copy2(zip_path, out_dir / zip_name)


    # Kopiuj zasoby graficzne obok archiwum, aby Kodi mogło wyświetlać ikony w repozytorium
    for asset_name in ("icon.png", "fanart.jpg", "fanart.png"):
        asset_src = addon_dir / asset_name
        if asset_src.exists():
            shutil.copy2(asset_src, target_dir / asset_name)

    return {
        "id": addon_id,
        "name": addon_name,
        "version": version,
        "zip_name": zip_name,
        "zip_rel": f"{addon_id}/{zip_name}",
        "xml_body": xml_body,
    }


def plain_listing(directory: Path) -> list[str]:
    """Linki w stylu autoindex (tekst = href) dla WSZYSTKICH plików i podkatalogów.

    Kodi zapamiętuje listing źródła przeglądanego w Menedżerze plików (g_directoryCache)
    i potem uznaje za nieistniejący każdy plik spoza tej listy - np. addons.xml.md5,
    co kończyło się błędem "Nieudane połączenie z repozytorium".
    """
    links = []
    for entry in sorted(directory.iterdir(), key=lambda e: (not e.is_dir(), e.name)):
        if entry.name in ("index.html", REPO_SUBDIR) or entry.name.startswith("."):
            continue
        name = html.escape(entry.name + ("/" if entry.is_dir() else ""))
        links.append(f'<a href="{name}">{name}</a><br>')
    return links


def mirror_repo_data(out_dir: Path, items: list[dict[str, str]]) -> None:
    """Kopiuje addons.xml, sumy i katalogi dodatków do docs/repo/ (źródło dla repository.mojekodi).

    Kopie w katalogu głównym zostają, żeby starsze wersje repozytorium (<=1.0.3) nadal
    mogły się zaktualizować.
    """
    repo_dir = out_dir / REPO_SUBDIR
    if repo_dir.exists():
        shutil.rmtree(repo_dir)
    repo_dir.mkdir(parents=True)
    for name in ("addons.xml", "addons.xml.md5", "addons.xml.sha256"):
        shutil.copy2(out_dir / name, repo_dir / name)
    for item in items:
        shutil.copytree(out_dir / item["id"], repo_dir / item["id"], ignore=shutil.ignore_patterns("index.html"))


def write_dir_indexes(out_dir: Path) -> None:
    """Prosty index.html (autoindex) w każdym podkatalogu docs/ - GitHub Pages nie listuje katalogów."""
    repo_dir = out_dir / REPO_SUBDIR
    for directory in sorted(p for p in out_dir.rglob("*") if p.is_dir()):
        if directory == repo_dir or repo_dir in directory.parents:
            continue
        rel = directory.relative_to(out_dir).as_posix()
        links = "\n".join(plain_listing(directory))
        (directory / "index.html").write_text(
            "<!doctype html>\n<html lang=\"pl\">\n"
            f"<head><meta charset=\"utf-8\"><title>Index of /{html.escape(rel)}/</title></head>\n"
            f"<body>\n<h1>Index of /{html.escape(rel)}/</h1>\n{links}\n</body>\n</html>\n",
            encoding="utf-8",
        )


def render_index_html(config: dict, items: list[dict[str, str]], out_dir: Path) -> str:
    title = html.escape(config.get("repo_title", "Moje Repo Kodi 21"))
    desc = html.escape(config.get("repo_description", ""))
    base_url = html.escape(config.get("base_url", ""))

    cards_html = []
    plain_links = plain_listing(out_dir)
    for item in items:
        zip_rel = html.escape(item["zip_rel"])
        aid = html.escape(item["id"])
        name = html.escape(item["name"])
        ver = html.escape(item["version"])
        cards_html.append(
            f'<a class="pkg" href="{zip_rel}" download>'
            f"<span><strong>{name}</strong> <small>({aid})</small></span>"
            f'<span class="ver">v{ver} · ZIP</span></a>'
        )

    return f"""<!doctype html>
<html lang="pl">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{title}</title>
  <style>
    :root {{ --bg:#0b1020; --fg:#e9f0ff; --muted:#9fb0d9; --card:#121a35; --line:#1f2a4d; --accent:#00a6ff; --accent2:#14f195; }}
    * {{ box-sizing:border-box; }}
    body {{ margin:0; font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif; background:var(--bg); color:var(--fg); line-height:1.6; }}
    .wrap {{ max-width:860px; margin:0 auto; padding:42px 20px; }}
    .badge {{ display:inline-block; font-size:.78rem; font-weight:700; letter-spacing:.08em; text-transform:uppercase; color:var(--accent2); margin-bottom:10px; }}
    h1 {{ margin:0 0 8px; font-size:2rem; }}
    p {{ color:var(--muted); margin:0 0 24px; }}
    .box {{ background:var(--card); border:1px solid var(--line); border-radius:16px; padding:22px; margin-bottom:20px; }}
    .pkg {{ display:flex; justify-content:space-between; align-items:center; gap:12px; padding:12px 14px; margin:10px 0; border:1px solid var(--line); border-radius:12px; color:var(--fg); text-decoration:none; transition:.2s; }}
    .pkg:hover {{ border-color:var(--accent); transform:translateY(-1px); }}
    .ver {{ color:var(--accent2); font-weight:600; font-size:.9rem; white-space:nowrap; }}
    code {{ background:#090e1c; padding:3px 8px; border-radius:6px; color:var(--accent); }}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="badge">Kodi 21 Omega · GitHub Pages</div>
    <h1>{title}</h1>
    <p>{desc}</p>
    <div class="box">
      <h3>Paczki do pobrania</h3>
      {''.join(cards_html)}
    </div>
    <div class="box">
      <h3>Instalacja na Android TV (Kodi 21)</h3>
      <p>W Kodi wejdź w <strong>Ustawienia → Menedżer plików → Dodaj źródło</strong> i wpisz adres:<br><code>{base_url}</code></p>
    </div>
  </div>
  <!-- Linki dla indeksera plików Kodi -->
  <div style="position:absolute;left:-9999px;width:1px;height:1px;overflow:hidden;">
    {chr(10).join(plain_links)}
  </div>
</body>
</html>
"""


def build_presets(root: Path, out_dir: Path) -> list[str]:
    """Pakuje katalogi z presets/<nazwa>/ do docs/presets/<nazwa>.zip (+ .sha256)."""
    presets_root = root / "presets"
    if not presets_root.exists():
        return []
    presets_out = out_dir / "presets"
    presets_out.mkdir(parents=True, exist_ok=True)
    built: list[str] = []
    for preset_dir in sorted(p for p in presets_root.iterdir() if p.is_dir()):
        zip_name = f"{preset_dir.name}.zip"
        zip_path = presets_out / zip_name
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for file_path in sorted(preset_dir.rglob("*")):
                if not file_path.is_file():
                    continue
                rel = file_path.relative_to(preset_dir)
                if should_exclude(rel):
                    continue
                zf.write(file_path, rel.as_posix())
        sha256_hex = hashlib.sha256(zip_path.read_bytes()).hexdigest()
        (presets_out / f"{zip_name}.sha256").write_text(f"{sha256_hex}  {zip_name}\n", encoding="utf-8")
        built.append(f"presets/{zip_name}")
    return built


def build_repository(root: Path, base_url_override: str | None = None) -> list[dict[str, str]]:
    config_path = root / "repo_config.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    if base_url_override:
        config["base_url"] = base_url_override.strip().rstrip("/")
        config_path.write_text(json.dumps(config, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    sync_base_url(root, config["base_url"])

    out_dir = root / config.get("output_dir", "docs")
    out_dir.mkdir(parents=True, exist_ok=True)

    built_items: list[dict[str, str]] = []
    for folder_name in config.get("addons_dirs", []):
        addon_dir = root / folder_name
        if not addon_dir.exists():
            raise FileNotFoundError(f"Brak katalogu dodatku: {addon_dir}")
        built_items.append(build_addon_zip(addon_dir, out_dir))

    addons_xml_lines = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>', "<addons>"]
    for item in built_items:
        addons_xml_lines.append(item["xml_body"])
    addons_xml_lines.append("</addons>\n")
    addons_xml_content = "\n".join(addons_xml_lines)

    # Walidacja wygenerowanego addons.xml
    ET.fromstring(addons_xml_content)

    addons_xml_path = out_dir / "addons.xml"
    addons_xml_bytes = addons_xml_content.encode("utf-8")
    addons_xml_path.write_bytes(addons_xml_bytes)

    md5_hex = hashlib.md5(addons_xml_bytes).hexdigest()
    sha256_hex = hashlib.sha256(addons_xml_bytes).hexdigest()
    (out_dir / "addons.xml.md5").write_text(md5_hex, encoding="utf-8")
    (out_dir / "addons.xml.sha256").write_text(sha256_hex, encoding="utf-8")

    mirror_repo_data(out_dir, built_items)
    build_presets(root, out_dir)
    write_dir_indexes(out_dir)
    (out_dir / "index.html").write_text(render_index_html(config, built_items, out_dir), encoding="utf-8")
    return built_items


def main() -> None:
    parser = argparse.ArgumentParser(description="Buduje paczki ZIP oraz indeks repozytorium Kodi.")
    parser.add_argument("--base-url", help="Nadpisuje bazowy URL GitHub Pages w repo_config.json i plikach.")
    args = parser.parse_args()

    root = Path(__file__).resolve().parent
    items = build_repository(root, base_url_override=args.base_url)
    for item in items:
        print(f"Zbudowano: {item['zip_rel']} (v{item['version']})")
    print("Wygenerowano: docs/addons.xml, docs/addons.xml.sha256, docs/addons.xml.md5, docs/index.html")


if __name__ == "__main__":
    main()
