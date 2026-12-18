# kismaros-foglaltsag

Börzsönyligeti konkurens szállások foglaltságának napi mérése, 60 éjszakára előre,
a mérés napját követő éjtől (az aznapi éjt kihagyjuk, mert az aznapi foglalást van,
ahol engedik, van, ahol nem).

## Mit csinál

A `Napi foglaltságmérés` workflow-t minden nap 05:00-kor (budapesti idő) egy Claude
ütemezett feladat indítja (`workflow_dispatch`, `forras=claude`), mert a GitHub saját
időzítője az új repóknál órákat késik vagy kimarad (2026. november). A workflow-ban
maradt két GitHub-időpont (05:00 és 06:00 UTC, azaz télen 06:00 és 07:00, nyáron 07:00 és
08:00 budapesti idő) csak tartalék: akkor mér, ha aznap még nincs mérés. Kézzel is indítható: Actions → Napi foglaltságmérés → Run workflow.
Minden indítás egy sort ír az `adatok/inditasok.csv`-be (nap, ki indította, indulás UTC,
mit csinált). Minden bekötött szállásnál lekéri a foglalási naptárat, és egy napi
pillanatképet ment:

- `adatok/napi/ÉÉÉÉ-HH-NN.csv` – `meres_nap;szallas_id;szallas;ej;allapot;nyers`
  - `ej`: az az éjszaka, amely azon a napon kezdődik (első: a mérés másnapja)
  - `allapot`: `foglalt` / `szabad` / `zarva` (a naptár lezártként jelöli) / `reszben`
    (több egységnél: van foglalt, de nem mind) / `ismeretlen`
  - `nyers`: a naptár eredeti jelölése (ellenőrzéshez)
- `adatok/naplo/ÉÉÉÉ-HH-NN.json` – a futás összesítője (szállásonként ok / hiba)

A napi pillanatképekből később kiszámolható a kihasználtság, és az is, hogy egy-egy
éjszaka hány nappal előre telt be.

## A gépről mért szállások (2026. 12. 07. óta)

Néhány szállás oldala a szerverközpontokból (pl. a GitHub gépeiről) jövő lekéréseket nem engedi
át, otthoni kapcsolatról viszont rendesen kiszolgál. Ezeket Attila gépe méri; hogy melyiket ki
méri, a `szallasok.csv` `hol` oszlopa mondja meg (`github` / `gep`):
- 8 RESnWEB-szállás (nethotelbooking.net robotszűrője, 12-07 óta): Bérc, 3SIDE, LombTerasz,
  Moodhouse, Forest Chill, Vörösbegy, MÁK, Woodland;
- 3 Rackhost-tárhelyű oldal (HTTP 403 a GitHubról, 12-13 óta): Aligvárlak, Lombkabin, Tölgyudvar.

`pc_meres.py`-t a Windows Feladatütemező indítja naponta 04:55-kor („Kismaros RESnWEB meres”), a
gépet alvó módból felébresztve; ha a gép teljesen ki van kapcsolva, bekapcsolás után fut.
Kimenet: `adatok/napi/ÉÉÉÉ-HH-NN_gep.csv` és `adatok/naplo/ÉÉÉÉ-HH-NN_gep.json` (12-13 előtt
`…_resnweb.csv/json`), indítások: `adatok/inditasok_pc.csv`. A GitHub `--hol github`-bal fut.
Egy nap teljes adata = az adott nap összes `adatok/napi/ÉÉÉÉ-HH-NN*.csv` fájlja.

### Hiányzó mérések pótlása (bevett módszer, Attila döntése, 2026-12-13)

Ha egy szállás mérése egy nap hibás volt vagy elmaradt, a `potlas.py` (minden GitHub-futás végén
magától lefut) a lezárt napokra pótolja: az éjek a szállás legutóbbi sikeres méréséből, az ablakon
túli éjek a hiány utáni első sikeres mérésből (ha még nincs, „ismeretlen”). A pótolt sorok külön
fájlban vannak: `adatok/napi/ÉÉÉÉ-HH-NN_potolt.csv`, `adatok/naplo/ÉÉÉÉ-HH-NN_potolt.json`; a `nyers`
oszlop `potolt:<forrás nap>|…`, a naplóban `"potolt": true`. Ezek NEM mért adatok: a betelési görbéhez
(mi változott egyik napról a másikra) ki kell hagyni őket. A szkript minden futáskor az összes
`_potolt` fájlt újraszámolja. A 2026-12-05 és 12-06 `_resnweb` fájljai ugyanígy, kézzel pótolt napok.

Udvarias tempó: ugyanarra a szerverre legalább 2 mp telik el két kérés között, HTTP 429-nél
(„túl sok kérés”) a mérés kivárja, amennyit a szerver kér (legfeljebb 2 percet), és újrapróbálja.
A RESnWEB szűrője 2026-12-14 óta sebességkorlátot is alkalmaz (a hajnali sorozat végén lévő házak
HTTP 403-at kaptak, órákkal később ugyanaz átment), 12-17 óta pedig 75 mp-es szünettel is csak
az első ház megy át, a többi üres (ellenőrző) választ kap: egy IP-címről pár perc alatt csak néhány
böngésző nélküli kérést enged, egy ház 4 kérés. Ezt betartjuk (nem játsszuk ki): egy házon belül
5 mp a kérések között, két ház között **6 perc** szünet. A gép `--ujraprobal 6`-tal fut: ami
átmeneti hibát kap (403/429, üres válasz, időtúllépés), azt 6 perc múlva még egyszer megpróbálja
(a naplóban `"ujraprobalva": true`). A reggeli gépes mérés így kb. 45 perc (05:40 körül végez);
a Feladatütemező időkorlátja 2 óra.

### Pótló kör a gépről (2026-12-18 óta)

`pc_meres.py --potlo`, a Feladatütemező 06:30-kor és 10:00-kor indítja („Kismaros potlo meres”,
alvásból ébresztve). Ami aznap a GitHubon vagy a gépen hibás maradt, azt a gépről leméri (a GitHub
gépeit a tárhelyek szűrői időnként kitiltják: 12-18-án 13 oldal nem engedte be a GitHubot, otthonról
mind rendben volt). Az eredmény a mai `_gep` fájlokba kerül, a naplóban `"kesobb_merve": "ÓÓ:PP"`,
a GitHub helyett mért szállásnál `"github_helyett": true`. Ami este sincs meg, azt másnap a
`potlas.py` pótolja.

## Felépítés

- `szallasok.csv` – a mért szállások, foglalómotorjuk és paraméterük
- `futtat.py` – a mérés (Python standard könyvtár; a RESnWEB-szállásokhoz Playwright + Chromium);
  kapcsolók: `--napok 60`, `--csak 1,2,3`, `--kimenet mappa`
- `meres/` – foglalómotoronkénti adapterek
  - `resnweb.py` – RESnWEB / nethotelbooking.net (get_events); ha az oldal AWS WAF ellenőrzést kér,
    Chromium böngészővel (Playwright) tölti be
  - `wpbc.py` – WP Booking Calendar (új: WPBC_AJX_CALENDAR_LOAD; régi: inline tömbök)
  - `wpbs.py` – WP Booking System (wpbs_refresh_calendar, jelmagyarázat alapján)
  - `appartman.py` – foglalas.appartman.hu (rooms + reservations)
  - `previo.py` – Previo (get-seasons)
  - `mphb.py` – MotoPress Hotel Booking (v6 REST, v5 ajax, v3/4 inline adat)
  - `egyedi.py` – egyedi naptárak: CozyStay (Lombkabin), Vadlesen, Mesebeli (házanként:
    param = accommodationId), Pinpoint / DOPBSP (Tölgy kabin); az `ahazxml` adapter
    megmaradt, de nincs használatban
- `teszt/` – egyszeri elérhetőségi teszt (2026. 11. 26.)

## Lefedettség

34 bejegyzés, a konkurencia-tábla 42 sorából 34-et fed le.

## Korlátok

- RESnWEB (8 szállás): a nethotelbooking.net 2026. 11. 26. este óta AWS WAF ellenőrzést
  (challenge) tesz az oldal elé, a sima HTTP-kérés HTTP 202-t és üres oldalt kap. Ezért ezeket
  egy Chromium böngésző tölti be a GitHub szerverén (szállásonként egy oldal + havonta egy
  naptárkérés). Ha az ellenőrzés szigorodik (pl. CAPTCHA), ezek a szállások hibára futnak.
- A foglalt nap nem mindig valódi foglalás: lehet a tulajdonos zárolása is. A napi
  adatokból ez részben kiszűrhető (ha egy éj röviddel előtte telik be, az foglalás).
- Vadlesen: a lista foglalásonként az érkezéstől a távozás napjáig sorolja a napokat
  (min. 2 éj = 3 dátum). A blokk utolsó napja távozás, annak éjszakája `szabad`
  („távozás napja” a `nyers` oszlopban). Távozás 15:00-ig, érkezés 12:00-tól, ezért
  távozási napra nem fogadnak új vendéget; ezek az éjek gyakorlatilag eladhatatlanok.
- Lombkabin (CozyStay): a naptár szinte minden napot tiltottnak mutat; ezt az élő
  oldallal ellenőriztük (2026. 11. 26.), egyezik.

Kihagyva a mérésből (Attila döntései, 2026. 11. 26. és 12. 01.):
- Redibo erdei vendégház: a GitHub szerveréről 403-mal tilt.
- Maroska (3 ház): a közös naptárból nem derül ki, melyik ház foglalt, így a foglaltsága
  nem összevethető.
- A Ház és A Hely: kézzel vezetett XML-naptár, 2026 szeptembere óta alig van benne
  bejegyzés, 2027-re egy sem – nyilvánvalóan nem vezetik, a foglaltságuk nem mérhető.
- Csuszka Vendégház és Maja Erdei Pihenőház: csak foglalási űrlap van, naptár nincs, így
  nincs mit leolvasni. 2026. 12. 01-ig „nincs bekötve” jelöléssel szerepeltek a naplóban,
  utána Attila kérésére kikerültek a `szallasok.csv`-ből.

A Mesebeli 2 háza két külön bejegyzés (16, 17).

## Adatsor

Az adatsor 2026. 12. 01-jén indul. A novemberi próbamérések (11. 26–30.) Attila kérésére
törölve lettek; a git-előzményben visszakereshetők.
