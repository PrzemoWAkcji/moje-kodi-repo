# Moje Repo + Mój Wizard Kodi (Uniwersalny — TV, PC, Box, Mobile)

Kompletny, otwarty i w pełni modyfikowalny odpowiednik zestawu **repozytorium + Wizard (w stylu PolishTeam / Cherry TV / cMaN)** dla **Kodi 20 (Nexus) i Kodi 21 (Omega)** na wszystkich platformach (**Android TV / Google TV, Windows, Linux, macOS, CoreELEC / LibreELEC, Fire TV, Mobile**) z automatycznymi aktualizacjami przez **GitHub Pages**.

---

## Co znajduje się w projekcie?

- `repository.mojekodi/` — uniwersalne repozytorium Kodi (`<dir>`) z plikami repozytorium w `docs/repo/` oraz sumami MD5/SHA-256.
- `presets/cmkodi_pl/` — gotowa polska konfiguracja skórki **Arctic Fuse 3** (menu **Filmy, Seriale, Sport, Bajki dla dzieci, TV na żywo, Dodatki, Radio**, widżety i wyszukiwanie TMDb) oraz odtwarzacze **TMDb Helpera** dla legalnych serwisów (Netflix, Disney+, Max, Player.pl, Polsat Box Go, CDA.pl, YouTube). Build ustawia też **polski język interfejsu** oraz **polski dźwięk i napisy** jako domyślne.
- `plugin.program.mojwizard/` — uniwersalny Wizard w czystym Pythonie 3 (bez obfuskacji i zewnętrznych zależności typu `six`/`future`):
  - **Buildy „z przepisu” (Instalacja / Aktualizacja)** z `docs/manifests/builds.json` + **Świeża instalacja** z automatycznym zachowaniem chronionych danych (**Save Data**).
  - **Moje repozytoria i dodatki (własne)** — w ustawieniach lub menu Wizarda możesz dodać własne adresy ZIP repozytoriów oraz ID dodatków; instalują się automatycznie razem z buildem i przetrwają każdy reset / Świeżą instalację.
  - **Przenośny eksport własnego Builda (.zip)** — podczas eksportu Wizard automatycznie zamienia lokalne ścieżki urządzenia na `special://home/` i `special://userdata/`, dzięki czemu build przygotowany np. na Windowsie lub Linuxie działa od razu na Android TV, telefonie czy drugim boxie.
  - **Buforowanie dopasowane do wersji Kodi i RAM urządzenia**:
    - na **Kodi 21 (Omega)** konfiguruje natywne ustawienia `filecache.*` przez JSON-RPC (i potrafi usunąć przestarzałe `<cache>` z `advancedsettings.xml`),
    - na **Kodi 20 (Nexus)** automatycznie zapisuje `<cache>` w `advancedsettings.xml`,
    - gotowe profile dla urządzeń **1–2 GB RAM** (TV / Stick / Box), **3–4 GB RAM** (Box / Tablet / Raspberry Pi) oraz **8 GB+ RAM** (PC / Mac / HTPC / Shield Pro).
  - **Konserwacja**: czyszczenie *Cache*, *Packages*, *Starych miniatur* (dynamicznie rozpoznaje `Textures*.db`), kompaktowanie baz (`VACUUM`), *Fresh Start*, *Auto-czyszczenie przy starcie*, konwersja ścieżek XML na `special://`, włączanie/wyłączanie wtyczek przez JSON-RPC.
  - **Kopie zapasowe i Save Data**: pełne kopie `Addons + Userdata` lub samego `Userdata`, **obsługa dysków sieciowych (`smb://`, `nfs://`)**, **rotacja archiwów** (limit ostatnich 3/5/10 kopii), **harmonogram automatycznych kopii**, przywracanie z dowolnego `.zip`, ochrona `sources.xml`, `favourites.xml`, `keymaps/` oraz wybranych `addon_data`.
  - **Menedżer Ulubionych i Mapowanie Pilota**: zmiana kolejności, nazw i usuwanie pozycji w `favourites.xml` pilotem + gotowe szablony `keymaps/` (Audio/Napisy/Info/Ulubione).
  - **Naprawiony SpeedTest i diagnostyka**: pomiar pingu, pobierania i wysyłania w czystym Pythonie 3 (Cloudflare HTTP), skaner martwych repozytoriów i źródeł, podgląd i **wyszukiwanie w `kodi.log`**, **wysyłanie loga na `paste.kodi.tv` z maskowaniem haseł/tokenów**, opcjonalny monitor błędów w tle, przełącznik *Debug Log* i *Nieznane źródła*.
  - **Instalator dodatków i APK**: własne listy w `docs/manifests/addons.json` i `docs/manifests/apk.json` (sekcja APK wyświetla się automatycznie na urządzeniach z Androidem).
- `build_repo.py` — skrypt pakujący `.zip`, generujący `addons.xml`, `addons.xml.sha256`, `addons.xml.md5` oraz `index.html` z pełną listą plików w każdym katalogu (wymagane przez Kodi: zapamiętuje listing przeglądanego źródła i ignoruje pliki spoza niego).
- `.github/workflows/build-repo.yml` — automatyczne budowanie i publikacja na **GitHub Pages** po każdym `git push`.

---

## Instalacja na dowolnym urządzeniu (Android TV, Windows, Linux, macOS, CoreELEC)

1. W Kodi wejdź w **Ustawienia → System → Dodatki** i włącz **Nieznane źródła**.
2. Wejdź w **Ustawienia → Menedżer plików → Dodaj źródło**.
3. Wpisz adres repozytorium:
   `https://przemowakcji.github.io/moje-kodi-repo`
   i nazwij źródło np. `MojeRepo`.
4. Wejdź w **Dodatki → Zainstaluj z pliku zip** → wybierz `MojeRepo` → `repository.mojekodi` → `repository.mojekodi-1.0.4.zip`.
5. Następnie **Zainstaluj z repozytorium → Moje Repo Kodi → Wtyczki programowe → Mój Wizard Kodi**.

---

## Jak zrobić własny uniwersalny Build?

1. Skonfiguruj Kodi wygodnie na komputerze lub głównym TV (skórka, widżety, legalne wtyczki, mapowanie pilota).
2. Otwórz **Mój Wizard Kodi → Kopie Zapasowe i Eksport Builda → Eksportuj konfigurację jako własny Build (.zip)** — Wizard oczyści tymczasowe pliki i automatycznie zamieni bezwzględne ścieżki na przenośne `special://`.
3. Wrzuć plik `.zip` do **GitHub Releases** w tym repozytorium i wpisz jego adres oraz numer `version` w `docs/manifests/builds.json`.
4. Zrób `git push` na `main` — wszystkie Twoje urządzenia (TV, PC, tablet, inne boxy) pobiorą build lub aktualizację automatycznie.
