# Intelligens futószalag és automatizált minőségellenőrző rendszer

A Python-program méretet, színt és minőségi pontszámot állít elő a virtuális szalagon haladó termékekhez. A Mosquitto MQTT-broker továbbítja a mérést a minőségellenőrzőhöz. Egy külön MQTT-kliens hajtja végre a terelőparancsot és közli a szimulált rekeszállapotot. A kezelő az élő Python-műszerfalon követheti a döntést, a visszaigazolást és a téves terelések számát.

[Műszaki jelentés](docs/MBQLEL_Hejner_Bálint_esszé.docx) · [Helyben lejátszható bemutató](docs/bemutato.mp4) · [Mérési összesítés](docs/mérések_v2/osszesites.json)

## Indítás Windows alatt

A december 12-i mérés Python 3.11.0, Mosquitto 2.1.4, Paho MQTT 2.2.0 és Matplotlib 3.8.4 környezetben készült. Az élő felülethez interaktív Matplotlib-háttér szükséges (például a Python telepítőjének Tcl/Tk összetevője). Az alábbi PowerShell-parancsok a projekt kibontott gyökérmappájában futnak. A Python és a Mosquitto telepítése után hozz létre saját környezetet.

```powershell
py -3.11 -m venv .venv-local
.\.venv-local\Scripts\python.exe -m pip install -r requirements-meres.txt
```

Ha a Mosquitto szolgáltatás már fut a gépen a 1883-as porton, indítható a program. Egyébként egy külön PowerShell-ablakban indítsd a helyi brokert a szokásos Windows-telepítési útvonalról.

```powershell
& "C:\Program Files\mosquitto\mosquitto.exe" -p 1883
```

A projekt ablakában:

```powershell
.\.venv-local\Scripts\python.exe -m src.run_system
```

A műszerfalon frissülnek a számlálók és a legutóbbi termékazonosítók. Az alapfutás 100 terméket generál 0,8 másodpercenként. Az ablak a futás végén megőrzi az utolsó állapotot. Korai bezárása esetén a háttérben befejeződik a már elindított sorozat. Egyszerre egy élő szimulációt futtass ugyanazon a brokeren. Más porthoz állítsd például a `$env:MQTT_PORT="1884"` változót. A további környezeti változókat a `.env.example` sorolja fel. Értékeiket a program az indító környezetből olvassa. Linux alatt a saját virtuális környezet `bin/python` értelmezőjét, a brokerhez a disztribúció Mosquitto-csomagját használd.

## Önálló terelőfolyamat

Az alapindítás külön MQTT-kapcsolatot nyit mind a négy kliensnek. A terelő saját folyamatban is futtatható. Indítsd el az első parancsot egy új terminálban. A csatlakozás visszaigazolása után egy másik terminálban futtasd a második parancsot, azonos brokerbeállításokkal.

```powershell
.\.venv-local\Scripts\python.exe -m src.diverter
.\.venv-local\Scripts\python.exe -m src.run_system --external-diverter
```

Minden új, P-0001-től újraszámozott sorozathoz indítsd újra a külön futtatott terelőt is. Futáson belül az azonosítók ismétlését a komponensek kiszűrik. Az újraindítások közötti állapotmegőrzés kívül esik ezen a modellen.

## A mérés megismétlése

Rövid élő próba érzékelő- és aktorhibával (új PowerShell-ablakban). A P-0017 terméknél szenzorhiba miatt selejtparancs keletkezik, de az aktor a jó rekeszt választja. A visszajelzés ezt hibaként jelzi.

```powershell
$env:RANDOM_SEED="43"
$env:ACTUATOR_SEED="8"
$env:MAX_PRODUCTS="20"
.\.venv-local\Scripts\python.exe -m src.run_system
```

```powershell
.\.venv-local\Scripts\python.exe -m src.verify --output meres-uj
```

A program külön, csak a saját gépről elérhető brokert indít szabad porton. Három 100 darabos sorozatot és 13 rögzített esetet futtat. A validáció döntést, rekeszt, visszaigazolást és darabszámot egyeztet. Az egyik mérést kétszer küldi el. Minden termékszakaszban ellenőrzi az üzenetszámot. Eltérés esetén hibával áll le. Létező eredménymappa helyett adj meg újat. Eltérő brokertelepítéshez használható a `--broker "teljes/elérési/út/mosquitto"` kapcsoló.

A termékek és a szimulált aktorhibák a megadott magokkal ismételhetők, az időeredmények a helyi géptől függenek. A `comparison` mező a 300 generált termékhez hasonlítja össze a parancsot figyelő kiindulási és a tényleges rekeszt is figyelő változatot. A kiindulási változat hét terelőhibát hagyott észrevétlenül. A visszaellenőrzés mind a hetet jelezte, téves riasztás nélkül. Három visszajelzés lépte túl a 30 ms-os termékközt.

## Automatizált tesztek

```powershell
.\.venv-local\Scripts\python.exe -m pytest -q
```

A 27 komponenseset broker nélkül is fut. A 28. teszt külön helyi Mosquitto brokert indít, és 13 irányított terméket ellenőriz. Ha a broker nem található a PATH-on vagy a szokásos Windows-helyen, ez a teszt kimarad. Egyedi telepítésnél add meg a végrehajtható fájlt a `MOSQUITTO_EXE` környezeti változóban a pytest indítása előtt. A teljes mérésnél ugyanaz a fájl a `--broker` kapcsolóval választható ki.

A választható Node-RED felületet Node-RED 4.1.18, Node.js 24.22.3 és FlowFuse Dashboard 1.38.0 verzióval ellenőriztük. A kéttermékes próbában a diagram egy elfogadott és egy selejt darabot, valamint nulla szenzor- és aktorhibát kapott. A szöveges visszajelzés a második termékhez a selejtrekeszt mutatta.

## Üzenetek és szabályok

A témanevek előtagja `factory/conveyor/`. Az üzenettörzs UTF-8 kódolású JSON.

| Téma | Tartalom |
|---|---|
| sensor | Termékazonosító, UTC idő, méret, szín, pontszám, szenzorállapot, szalagpozíció |
| decision | Döntés, oklista, helyi feldolgozási idő és az azonos gépes mérés monoton fogadási időpontja |
| actuator | Terelőparancs és célrekesz |
| verification | Elvárt és tényleges rekesz, sikeresség |
| metrics | Összesített darabszámok, a broker az utolsó értéket megőrzi |
| status | A generálás indulása és vége, megőrzött állapot |

A megfelelő termék mérete 9–11 modellegység (határokkal együtt), színe kék vagy zöld, egész minőségi pontszáma legalább 70. Az azonosítható termék értelmezhetetlen vagy hiányzó mérés esetén selejtparancsot kap. A virtuális aktor az elvárt és a tényleges rekeszt is közli. Az ismételt azonosítót ugyanaz a futó vezérlő egyszer dolgozza fel.

## Fájlok

- `src/` – szimuláció, minősítő, MQTT-kliensek, élő műszerfal és mérőprogram.
- `tests/` – pytest-komponensvizsgálatok és brokeres integrációs teszt.
- `docs/mérések_v2/` – a külön terelővel készült mérés. A négy JSONL-fájl az üzeneteket, a CSV az azonosítónként összerendelt adatokat, az összesítő a környezetet és az eredményeket tartalmazza.
- `docs/mérések/` – a korábbi, közös modulban szimulált terelő eredeti mérési naplói.
- `docs/ábrák/` – a jelentés komponensdiagramja, szekvenciadiagramja és időeloszlása SVG formátumban.
- `docs/bemutato.mp4` – 20 termék élő helyi MQTT-próbája, külön folyamatban futó terelővel. A P-0017 termék hibája a videó utolsó szakaszán látható.
- `nodered/flows.json` – választható második felület. Node-RED-ben telepítsd az `@flowfuse/node-red-dashboard` csomagot, importáld a JSON-t, ellenőrizd a Mosquitto broker címét, majd Deploy. A műszerfal alapútvonala `/dashboard/`. A mellékelt mérésekhez a Python-műszerfal tartozik.
