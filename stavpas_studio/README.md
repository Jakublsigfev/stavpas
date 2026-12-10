# Stavpas Studio

Přenosné vývojové prostředí pro Python, vzhledem a ovládáním podobné Spyderu.
Běží na Windows přímo z flashky, bez instalace.

![Náhled okna](docs/nahled.png)

```
+-----------------------------+------------------------------------------+
|                             |  Nápověda | Proměnné | Grafy | Soubory   |
|           Editor            +------------------------------------------+
|   (záložky, buňky # %%)     |  Konzole | Historie | Log                |
+-----------------------------+------------------------------------------+
```

## Co umí

- **Editor**: zvýraznění syntaxe Pythonu, čísla řádků, buňky `# %%` s oddělovací čárou,
  automatické odsazení, zakomentování `Ctrl+1`, hledání `Ctrl+F`, víc souborů v záložkách.
- **Spouštění jako ve Spyderu**: `F5` soubor, `Ctrl+Enter` buňka, `Shift+Enter` buňka a posun
  na další, `F9` výběr nebo řádek, tlačítko Stop (`Ctrl+C` v konzoli) přeruší běh.
- **Konzole** s výzvami `In [n]:` / `Out[n]:`, víceřádkovými příkazy, historií (šipky) a podporou `input()`.
  Kód běží ve vlastním vlákně, okno nezamrzne.
- **Průzkumník proměnných** (název, typ, velikost, hodnota; dvojklik zobrazí celou hodnotu).
- **Nápověda** k objektu pod kurzorem (`Ctrl+I`).
- **Grafy**: obrázky z matplotlibu se po spuštění zobrazí v panelu Grafy, lze je uložit jako PNG.
- **Soubory**: průzkumník složky projektů na flashce.
- **Historie** příkazů a **Log** aplikace.
- Tmavý a světlý motiv, panely lze přesouvat, vytahovat a skrývat (Zobrazit → Panely).
- Neuložené soubory se každých 30 s a při zavření ukládají na flashku a při dalším spuštění se obnoví.

## Přenositelnost (běh z USB)

- Aplikace se spouští přímo z flashky bez instalace, jedním spuštěním (`start.bat`, případně `stavpas_studio.py`).
- Python ani knihovny se na PC neinstalují. Pokud na flashce leží přenosný Python (WinPython),
  použije se ten. Jinak se použije Python nainstalovaný na PC, pokud nějaký je (jen se z něj čte).
- Všechny soubory aplikace, model i konfigurace leží na flashce. Aplikace nezapisuje do systémových
  složek PC ani do registru.
- Dočasné soubory (historie, log, rozpracované projekty) se ukládají do složky `data` na flashce,
  ne do `%TEMP%` ani do profilu uživatele.
- Po odpojení flashky na PC nezůstanou žádná data aplikace.

> Přenosný Python z flashky má přednost před Pythonem na PC záměrně: knihovny (PySide6) jsou
> stažené na flashce pro konkrétní Python. Python z PC se použije jen tehdy, když na flashce žádný není.

### Jak je to zajištěno v kódu

| Opatření | Kde |
|---|---|
| Všechny cesty se počítají relativně ke složce aplikace (`os.path.dirname(__file__)`), žádné absolutní cesty | `stavpas_core/portable.py` |
| `TEMP`, `TMP`, `tempfile.tempdir` → `data\tmp` na flashce | `portable.setup()`, `nastroje\prostredi.bat` |
| `USERPROFILE`, `HOME`, `APPDATA`, `LOCALAPPDATA` → `data\home`, takže `os.path.expanduser("~")` míří na flashku | totéž |
| Cache knihoven (matplotlib, IPython, Jupyter, pip) → flashka, pip bez cache | totéž |
| Žádné `__pycache__` (`PYTHONDONTWRITEBYTECODE`, `sys.dont_write_bytecode`) | `stavpas_studio.py` |
| Nenačítají se balíčky z profilu uživatele PC (`PYTHONNOUSERSITE`) | totéž |
| Nastavení v JSON na flashce, žádné `QSettings` ani registr | `stavpas_core/config.py` |
| Souborové dialogy Qt místo nativních (nativní dialog Windows zapisuje naposledy otevřené soubory do registru a do Recent) | `stavpas_core/dialogs.py` |
| Při startu a ukončení se vyprázdní `data\tmp` | `portable.clean_tmp()` |
| Kontrola za běhu: Nápověda → **Kontrola přenositelnosti** ukáže, kam míří všechny cesty | `MainWindow.show_portability()` |

Test `tests/test_portable.py` ověřuje, že po zapnutí přenosného režimu všechny tyto cesty leží ve složce aplikace.

### Známá omezení

- **Úplně beze stopy to nejde.** Windows si i tak vede vlastní záznamy: Prefetch (záznam o spuštění
  `python.exe`), seznam naposledy připojených USB zařízení a protokol událostí. Aplikace do nich
  nezapisuje, ale operační systém ano. Aplikace to neobchází.
- **Zamčené PC.** Některé počítače mají spouštění programů z USB zakázané (skupinové zásady,
  AppLocker, antivir). To není chyba aplikace a v kódu se to neřeší.
- Přerušení (Stop) se projeví až ve chvíli, kdy běžící kód vrátí řízení Pythonu. Dlouhé volání
  v C knihovně (např. `time.sleep(60)`) doběhne celé.
- Kód uživatele běží ve stejném procesu jako okno (podobně jako jednodušší IDE). Volání
  `os._exit()` nebo pád C knihovny proto ukončí celou aplikaci; neuložené soubory jsou ale
  zálohované v `data\rozpracovane`.

## Příprava flashky (jednou, na PC s internetem)

1. Zkopírujte složku `stavpas_studio` na flashku.
2. Stáhněte **WinPython** (stačí verze „dot“) z <https://winpython.github.io> a rozbalte ho do
   složky `stavpas_studio\python` na flashce. Rozbalení je jen kopírování souborů, nic se neinstaluje.
3. Spusťte `nastroje\priprav_flashku.bat`. Stáhne PySide6 (a volitelně matplotlib) do složky
   `stavpas_studio\lib` na flashce.
4. Hotovo. Aplikace se spouští souborem `start.bat`.

Výsledná struktura na flashce:

```
stavpas_studio\
  start.bat              spuštění (bez okna konzole)
  start_ladeni.bat       spuštění s viditelnou konzolí, když něco nejde
  stavpas_studio.py      vstupní bod (lze spustit i přímo)
  stavpas_core\          zdrojové kódy aplikace
  config\                výchozí konfigurace (jen se čte)
  model\                 model
  nastroje\              prostredi.bat, priprav_flashku.bat
  python\                přenosný WinPython        (není v gitu)
  lib\                   PySide6, matplotlib        (není v gitu)
  data\                  vše, co aplikace zapisuje  (není v gitu)
    tmp\  home\  cache\  config\  logs\  projekty\  rozpracovane\  historie.py
```

## Vývoj a testy

```
python -m pip install --target lib -r requirements.txt
python -m pytest tests          # GUI test běží i bez displeje (offscreen)
```
