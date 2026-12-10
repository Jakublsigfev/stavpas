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
- **Vývojový diagram → kód** a **slovní zadání → kód** s lokální AI (viz níže), bez internetu.
- Tmavý a světlý motiv, panely lze přesouvat, vytahovat a skrývat (Zobrazit → Panely).
- Neuložené soubory se každých 30 s a při zavření ukládají na flashku a při dalším spuštění se obnoví.

## Hlavní účel: z vývojového diagramu nebo slovního zadání správný program v Pythonu

### Vývojový diagram → kód (záložka **Vývojový diagram**, `Ctrl+D`)

![Vývojový diagram](docs/diagram.png)

- Bloky: **Začátek, Vstup, Příkaz, Rozhodnutí, Výstup, Konec**. Když je vybraný blok, nový se
  umístí pod něj a rovnou se spojí šipkou. Z rozhodnutí je první šipka **ANO**, druhá **NE**
  (dvojklik na šipku je prohodí). Šipky se dají kreslit i tažením pravým tlačítkem myši.
- Dvojklik upraví text bloku. Píše se školní zápis: `a, b` / `s ← a + b` / `i ≤ n` /
  `x mod 2 = 0` / `"Součet:", s`. Převede se na Python (`←` na `=`, `=` v podmínce na `==`,
  `mod` na `%`, `div` na `//`, `≤` na `<=`, `x++` na `x += 1` …).
- **▶ Vytvořit kód z diagramu** (`F6`) převede diagram **okamžitě a bez AI**, podle pevných
  pravidel: rozhodnutí se spojenými větvemi → `if / elif / else`, rozhodnutí s návratem →
  `while`, šipka zpět z rozhodnutí na konci → `while True: … break`, výskok z cyklu uprostřed →
  `break`. Je to tedy rychlé a vždy to přesně odpovídá diagramu.
- **Pro jistotu ověřit pomocí AI** (zapnuto ve výchozím stavu): kód z pravidel se otevře hned a AI
  pak celý diagram zkontroluje. Pokud kód odpovídá, oznámí „AI potvrdila“. Pokud najde chybu,
  otevře opravenou verzi vedle jako `diagram_ai.py`, abyste je mohli porovnat.
- Tlačítko **Kód pomocí AI** nechá celý program napsat od začátku jen AI.
- Bloky se slovním popisem (např. „spočítej obsah kruhu“) se označí červeně a jen ty dopíše AI.
  Diagram, který strukturovaně převést nejde, napíše celý AI.
- Diagram se průběžně ukládá na flashku a lze ho uložit jako `.diagram.json` nebo PNG.

![Kód z diagramu](docs/diagram_kod.png)

### Slovní zadání → kód (panel **AI asistent → Zadání → program**, `Ctrl+Shift+Z`)

- Vložíte zadání, kliknete **▶ Napsat program** (`Ctrl+Enter`). Kód se během psaní zobrazuje
  a hotový program se otevře v editoru jako nový soubor. Spustíte ho klávesou `F5`.
- Zaškrtnutím *Přidat i vývojový diagram* dostane AI zadání i diagram zároveň.
- **Ověření testy:** AI k programu napíše i testy (co zadat z klávesnice a co má vyjít).
  Aplikace program sama spustí v odděleném procesu s limitem 5 s. Když spadne, nekončí nebo
  vypíše něco jiného, dostane AI přesný popis chyby a program opraví. Až 3 opravy, včetně
  syntaktických chyb. Výsledek je vidět v panelu („✔ testy 3/3 prošly“) a testy jsou jako
  komentář na konci programu. Když se testy nepodaří splnit, panel to jasně napíše.
- Generování je deterministické (teplota 0, pevný seed): stejné zadání dá stejný program.
- **Časový limit 4 minuty na odpověď** (`ai_time_limit` v konfiguraci, v sekundách).
  - Před každou opravou aplikace odhadne podle délky předchozího kola, jestli se oprava stihne.
    Když ne, skončí včas a použije verzi, která zatím prošla nejvíc testy, a napíše to.
  - Když limit vyprší uprostřed psaní, odpověď se zastaví a použije se nejlepší dosavadní verze.
  - Když se nestihne ani první verze, panel doporučí rychlejší model.
- AI má pevné pokyny pro školní úlohy: `input()` s převodem typu, `print()`, jen standardní
  knihovna, ošetření okrajových případů, komentáře česky, odpověď jen kódem (rychlejší).

## Lokální AI model

- Běží přes [llama.cpp](https://github.com/ggml-org/llama.cpp) (`ai\llama\llama-server.exe`)
  jen na procesoru, grafická karta není potřeba. Vše je na flashce, internet není potřeba.
- Modely (Qwen2.5-Coder Instruct, GGUF Q4_K_M), přepínají se v panelu AI:

| Model | Velikost | RAM | Odhad na CPU 3,4 GHz | Použití |
|---|---|---|---|---|
| 7B – přesný (výchozí) | 4,7 GB | ~6 GB | 4–8 tokenů/s, program na 30 řádků ≈ 1 min | nejvyšší správnost |
| 3B – rychlý | 2,0 GB | ~3 GB | 10–18 tokenů/s, ≈ 20–30 s | rychlé úlohy |
| 1.5B (`--maly`) | 1,0 GB | ~2 GB | 20–35 tokenů/s | slabé PC |

  Rychlosti jsou odhad, skutečná rychlost se po každé odpovědi zobrazí v panelu (tok/s).
- **Zrychlení bez ztráty přesnosti – spekulativní dekódování:** malý model Qwen2.5-Coder 0.5B
  napřed odhaduje další slova a velký model je jen hromadně potvrzuje. Výsledek je stejný,
  jako by psal sám velký model, u kódu to bývá 1,5–2× rychlejší. Když by to stažená verze
  llama.cpp neuměla, server se automaticky spustí bez toho (`ai_draft` v konfiguraci).
- Zpracování zadání používá všechna vlákna procesoru (`-tb`), generování polovinu (fyzická jádra).
- Intel integrovaná grafika se nepoužívá: s llama.cpp na ní bývá zrychlení malé nebo žádné,
  protože sdílí paměť s procesorem.
- Model se začne načítat na pozadí hned po spuštění aplikace (`ai_preload`), takže je při prvním
  dotazu připravený. Načtení 7B z flashky trvá podle rychlosti USB asi 1–3 minuty.
- Server poslouchá jen na `127.0.0.1`. Ukončí se s aplikací a na Windows i při jejím pádu
  (Job objekt), takže flashku jde bezpečně odpojit. **AI → Vypnout AI model** uvolní paměť.
- Panel AI má i **Chat** s tlačítky *Vysvětli kód*, *Najdi chybu* (přiloží poslední chybu
  z konzole), *Okomentuj*, *Vylepši* a *Vložit kód do editoru*.
- Nastavení v `config\default_config.json`: `ai_model_file`, `ai_preload`, `ai_context`,
  `ai_threads`, `ai_temperature`, `ai_max_tokens`, `ai_start_timeout`, `ai_tests`, `ai_draft`, `ai_time_limit`.

Implementace: `stavpas_core/codegen.py` (převod diagramu bez AI), `stavpas_core/flowchart.py`
(editor diagramů), `stavpas_core/ai.py` (server, model, zadání → program). Testy:
`tests/test_codegen.py` (vygenerovaný kód se spouští a kontroluje výstup), `tests/test_flowchart_gui.py`,
`tests/test_ai.py` (proti náhradě serveru `tests/fake_llama_server.py`).

## Přenositelnost (běh z USB)

- Aplikace se spouští přímo z flashky bez instalace, jedním spuštěním (`start.bat`, na Macu `start.command`, případně `stavpas_studio.py`).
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
| Cache knihoven (matplotlib, IPython, Jupyter, pip, llama.cpp) → flashka, pip bez cache | totéž |
| AI server: pracovní složka `data\tmp`, výstup do `data\logs\llama-server.log`, jen `127.0.0.1`, bez proxy | `stavpas_core/ai.py` |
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
- Malý lokální model se může mýlit, odpovědi je potřeba ověřit. Na pomalém PC může odpověď trvat
  i desítky sekund.
- Kód uživatele běží ve stejném procesu jako okno (podobně jako jednodušší IDE). Volání
  `os._exit()` nebo pád C knihovny proto ukončí celou aplikaci; neuložené soubory jsou ale
  zálohované v `data\rozpracovane`.

## Příprava flashky (jednou, na PC s internetem)

1. Zkopírujte složku `stavpas_studio` na flashku.
2. Stáhněte **WinPython** (stačí verze „dot“) z <https://winpython.github.io> a rozbalte ho do
   složky `stavpas_studio\python` na flashce. Rozbalení je jen kopírování souborů, nic se neinstaluje.
3. Spusťte `nastroje\priprav_flashku.bat`. Stáhne PySide6 a matplotlib do složky
   `stavpas_studio\lib`, program llama.cpp do `ai\llama` a AI modely 7B, 3B a pomocný 0.5B
   do `model` (vše na flashku, celkem asi 7,5 GB – flashka aspoň 16 GB, ideálně USB 3).
   Jen rychlý model: `nastroje\priprav_flashku.bat --rychly`, pro slabé PC `--maly`.
   Model lze také zkopírovat ručně: jakýkoli soubor `.gguf` vložený do složky `model`.
4. Hotovo. Aplikace se spouští souborem `start.bat`.

### macOS (MacBook)

Stejná flashka může sloužit pro Windows i pro Mac: každý systém má vlastní knihovny
(`lib` / `lib_mac`) a vlastní llama.cpp (`ai\llama` / `ai/llama_mac`), modely `.gguf` jsou společné.
Na flashku s modely 7B+3B se nevejde FAT32 (max. 4 GB na soubor) – použijte **exFAT**,
ten umí Windows i Mac.

1. Python: buď ho mějte na Macu (z <https://www.python.org/downloads/macos/>), nebo pro úplnou
   přenositelnost rozbalte přenosný Python (python-build-standalone, balíček `install_only`
   pro `aarch64-apple-darwin`) do složky `stavpas_studio/python_mac` na flashce.
2. Na Macu s internetem spusťte `nastroje/priprav_flashku.command` (stáhne PySide6 do
   `lib_mac/pyX.Y`, llama.cpp pro Mac do `ai/llama_mac` a modely, pokud ještě nejsou).
3. Spouští se dvojklikem na `start.command`.
   - Při prvním spuštění může macOS hlásit „nelze otevřít, neznámý vývojář“: klikněte na soubor
     pravým tlačítkem → **Otevřít** → **Otevřít**. Případně v Terminálu: `bash start.command`.
   - Na Macu s čipem Apple (M1 a novější) AI běží na grafice (Metal) a je výrazně rychlejší než
     na PC s Intel grafikou – model 7B typicky 15–30 tok/s.
4. Zkratky `Ctrl+…` jsou na Macu `Cmd+…`.

Známá omezení na Macu (podobně jako u Windows, OS si vede vlastní záznamy): macOS si může uložit
stav okna (Saved Application State), Terminál zapíše řádek se spuštěním do historie shellu
uživatele a Finder ukládá na flashku skryté soubory `.DS_Store` a `._*`. Aplikace sama do
domovské složky nic nezapisuje (HOME, TMPDIR a cache jsou přesměrované na flashku).

Výsledná struktura na flashce:

```
stavpas_studio\
  start.bat              spuštění na Windows (bez okna konzole)
  start.command          spuštění na macOS (dvojklik)
  start_ladeni.bat       spuštění s viditelnou konzolí, když něco nejde
  stavpas_studio.py      vstupní bod (lze spustit i přímo)
  stavpas_core\          zdrojové kódy aplikace
  config\                výchozí konfigurace (jen se čte)
  model\                 AI model (*.gguf)           (soubor modelu není v gitu)
  ai\llama\              llama-server.exe            (není v gitu)
  nastroje\              prostredi.bat/.sh, priprav_flashku.bat/.command, priprav_ai.py
  python\                přenosný WinPython        (není v gitu)
  lib\                   PySide6, matplotlib        (není v gitu)
  lib_mac/, ai/llama_mac/, python_mac/   totéž pro macOS (není v gitu)
  data\                  vše, co aplikace zapisuje  (není v gitu)
    tmp\  home\  cache\  config\  logs\  projekty\  rozpracovane\  historie.py
```

## Vývoj a testy

```
python -m pip install --target lib -r requirements.txt
python -m pytest tests          # GUI test běží i bez displeje (offscreen)
```
