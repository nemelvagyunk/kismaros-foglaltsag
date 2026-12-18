"""A gépről mért szállások napi mérése (szallasok.csv: hol=gep).

Ezek oldala a szerverközpontokból (pl. a GitHub gépeiről) jövő lekéréseket nem engedi át, otthoni
kapcsolatról viszont rendesen kiszolgál:
  - 8 RESnWEB-szállás (nethotelbooking.net robotszűrője, 2026-12-07 óta): Bérc, 3SIDE, LombTerasz,
    Moodhouse, Forest Chill, Vörösbegy, MÁK, Woodland;
  - 3 Rackhost-tárhelyű oldal (HTTP 403 a GitHubról, 2026-12-13 óta): Aligvárlak, Lombkabin, Tölgyudvar.
A többit a GitHub méri.

A Windows Feladatütemező indítja naponta 04:55-kor („Kismaros RESnWEB meres”), és ehhez a gépet
alvó módból fel is ébreszti; ha a gép teljesen ki van kapcsolva, bekapcsolás után fut le. Lépések:
  git pull → ha ma még nincs gépes mérés: python futtat.py --hol gep --utotag _gep --ujraprobal 6
  (a RESnWEB-házak között 6 perc szünettel – a szűrő egy IP-ről csak pár kérést enged pár perc
  alatt –; az átmenetileg hibásakat 6 perc múlva még egyszer; ~45 perc, hibák esetén akár 1,5 óra)
  → adatok/napi/ÉÉÉÉ-HH-NN_gep.csv, adatok/naplo/ÉÉÉÉ-HH-NN_gep.json
  (2026-12-13 előtt: ..._resnweb.csv / .json)
  → egy sor az adatok/inditasok_pc.csv-ben → commit + push a GitHubra.
Részletes napló a gépen: pc_meres.log (nincs a repóban).
Kézi futtatás: python pc_meres.py

Pótló kör (2026-12-18 óta): python pc_meres.py --potlo — a Feladatütemező 06:30-kor és 10:00-kor
indítja („Kismaros potlo meres”). Megnézi a mai GitHub-naplót (adatok/naplo/ÉÉÉÉ-HH-NN.json) és a
gépes naplót (…_gep.json), és ami ma valamelyikben hibás lett és még nincs meg, azt a gépről
lemérik (a GitHub gépeit a tárhelyek szűrői néha napokra kitiltják, a RESnWEB pedig hajnalban
ellenőrző választ adhat). Az eredmény a mai _gep fájlokba kerül, a naplóban "kesobb_merve": "ÓÓ:PP",
a GitHub helyett mért szállásnál "github_helyett": true. Ha a mai gépes mérés még meg sem volt,
legfeljebb 30 percig vár rá (a reggeli feladat is fut), aztán maga futtatja le. Ha nincs mit
pótolni, nem csinál semmit.
"""
import csv
import datetime as dt
import json
import os
import shutil
import tempfile
import pathlib
import subprocess
import sys
import time
from zoneinfo import ZoneInfo

HELY = pathlib.Path(__file__).resolve().parent
NAPLO = HELY / "pc_meres.log"
ABLAK_NELKUL = 0x08000000 if os.name == "nt" else 0  # ne villanjon fel konzolablak


def log(szoveg):
    with open(NAPLO, "a", encoding="utf-8") as f:
        f.write(f"{dt.datetime.now():%Y-%m-%d %H:%M:%S} {szoveg}\n")


def fut(*parancs, ellenoriz=True):
    r = subprocess.run(parancs, cwd=HELY, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", creationflags=ABLAK_NELKUL)
    log(f"$ {' '.join(map(str, parancs))} -> {r.returncode}\n{(r.stdout or '')[-3000:]}{(r.stderr or '')[-1500:]}")
    if ellenoriz and r.returncode:
        raise RuntimeError(f"{parancs[0]} {parancs[1]} hibával állt le ({r.returncode})")
    return r


def git_pull():
    # alvásból ébredés után a hálózat néha csak fél perc múlva áll fel
    for kiserlet in range(6):
        if fut("git", "pull", "--rebase", "--quiet", ellenoriz=False).returncode == 0:
            return
        time.sleep(20)
    raise RuntimeError("a git pull 2 percig sem sikerült (nincs hálózat?)")


def feltolt(fajlok, uzenet, zaro_log):
    fut("git", "add", "--", *[f for f in fajlok if (HELY / f).exists()])
    fut("git", "commit", "--quiet", "-m", uzenet)
    for _ in range(2):
        fut("git", "pull", "--rebase", "--quiet")
        if fut("git", "push", "--quiet", ellenoriz=False).returncode == 0:
            log(zaro_log)
            return
    raise RuntimeError("a feltöltés (git push) nem sikerült")


def potlo():
    """A ma hibásan maradt szállások (GitHub vagy gép) utólagos mérése a gépről."""
    nap = dt.datetime.now(ZoneInfo("Europe/Budapest")).date().isoformat()
    log(f"--- pótló kör ({nap})")
    git_pull()
    gep_naplo = HELY / "adatok" / "naplo" / f"{nap}_gep.json"
    gh_naplo = HELY / "adatok" / "naplo" / f"{nap}.json"
    if not gep_naplo.exists():
        # ha a gép reggel ki volt kapcsolva, bekapcsoláskor a reggeli és a pótló feladat egyszerre
        # indul: megvárjuk, hogy a reggeli mérés elkészüljön (legfeljebb 30 percig)
        log("a mai gépes mérés még nincs meg – várok rá (legfeljebb 30 perc)")
        for _ in range(30):
            time.sleep(60)
            if gep_naplo.exists():
                break
        else:
            log("30 perc alatt sem készült el – most lefuttatom")
            return main(pull=True)
        time.sleep(60)  # a reggeli feladat feltöltése
        git_pull()
    gep = json.loads(gep_naplo.read_text(encoding="utf-8"))
    rendben = {s["id"] for s in gep["szallasok"] if s["eredmeny"] == "ok"}
    hibas = [s for s in gep["szallasok"] if s["eredmeny"] == "hiba"]
    if gh_naplo.exists():
        gh = json.loads(gh_naplo.read_text(encoding="utf-8"))
        hibas += [s for s in gh["szallasok"] if s["eredmeny"] == "hiba" and s["id"] not in rendben]
    else:
        log("a mai GitHub-mérés még nincs meg – csak a gépes hibákat nézem")
    hibas = [s for s in hibas if s["id"] not in rendben]
    if not hibas:
        log("nincs mit pótolni")
        return
    ids = [s["id"] for s in hibas]
    log(f"pótlandó: {', '.join(s['szallas'] for s in hibas)}")
    ido = dt.datetime.now().strftime("%H:%M")
    tmp = tempfile.mkdtemp(prefix="kismaros_potlo_")
    try:
        # itt nincs második kör: a 06:30-as után a 10:00-s pótló kör próbálja újra, ami kimaradt
        fut(sys.executable, "futtat.py", "--napok", "60", "--csak", ",".join(ids),
            "--kimenet", tmp, ellenoriz=False)
        uj_naplo = pathlib.Path(tmp) / "naplo" / f"{nap}.json"
        if not uj_naplo.exists():
            raise RuntimeError("a pótló mérés nem írt naplót")
        uj = {s["id"]: s for s in json.loads(uj_naplo.read_text(encoding="utf-8"))["szallasok"]}
        uj_ok = {i for i, s in uj.items() if s["eredmeny"] == "ok"}
        uj_sorok = list(csv.reader(open(pathlib.Path(tmp) / "napi" / f"{nap}.csv", encoding="utf-8"),
                                   delimiter=";"))[1:]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    sorrend = [r["id"] for r in csv.DictReader(open(HELY / "szallasok.csv", encoding="utf-8"), delimiter=";")]
    if uj_ok:
        napi = HELY / "adatok" / "napi" / f"{nap}_gep.csv"
        regi = list(csv.reader(open(napi, encoding="utf-8"), delimiter=";"))
        osszes = [r for r in regi[1:] if r[1] not in uj_ok] + [r for r in uj_sorok if r[1] in uj_ok]
        osszes.sort(key=lambda r: (sorrend.index(r[1]) if r[1] in sorrend else 999, r[3]))
        with open(napi, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(regi[0])
            w.writerows(osszes)
        gep_ids = [s["id"] for s in gep["szallasok"]]
        for s in hibas:
            if s["id"] not in uj_ok:
                continue
            b = dict(uj[s["id"]])
            b.update({"elso_hiba": s["hiba"], "kesobb_merve": ido})
            if s["id"] in gep_ids:
                gep["szallasok"][gep_ids.index(s["id"])] = b
            else:
                b["github_helyett"] = True
                gep["szallasok"].append(b)
        gep["szallasok"].sort(key=lambda s: sorrend.index(s["id"]) if s["id"] in sorrend else 999)
        gep_naplo.write_text(json.dumps(gep, ensure_ascii=False, indent=1), encoding="utf-8")
    meg_hibas = [s["szallas"] for s in hibas if s["id"] not in uj_ok]
    nevek = ", ".join(s["szallas"] for s in hibas if s["id"] in uj_ok) or "–"
    with open(HELY / "adatok" / "inditasok_pc.csv", "a", encoding="utf-8", newline="") as f:
        f.write(f"{nap};pc-potlo;{ido};pótló kör: {len(uj_ok)} rendben ({nevek}), {len(meg_hibas)} hiba"
                + (f" ({', '.join(meg_hibas)})" if meg_hibas else "") + "\n")
    feltolt([f"adatok/napi/{nap}_gep.csv", f"adatok/naplo/{nap}_gep.json", "adatok/inditasok_pc.csv"],
            f"Pótló kör {nap} {ido} – a gépről ({len(uj_ok)}/{len(hibas)} rendben)",
            f"pótló kör kész: {len(uj_ok)} rendben, {len(meg_hibas)} hiba, feltöltve")


def main(pull=True):
    nap = dt.datetime.now(ZoneInfo("Europe/Budapest")).date().isoformat()
    naplo_fajl = HELY / "adatok" / "naplo" / f"{nap}_gep.json"
    log(f"--- indulás ({nap})")
    if pull:
        git_pull()
    if naplo_fajl.exists():
        log("a mai gépes mérés már megvan, kihagyva")
        return
    # --ujraprobal 6: ami a hajnali sorozatban átmeneti hibát kap (RESnWEB-szűrő, 403/429,
    # időtúllépés), azt 6 perc múlva még egyszer megpróbáljuk
    meres = fut(sys.executable, "futtat.py", "--napok", "60", "--hol", "gep", "--utotag", "_gep",
                "--ujraprobal", "6", ellenoriz=False)
    ok = hiba = 0
    if naplo_fajl.exists():
        sz = json.loads(naplo_fajl.read_text(encoding="utf-8"))["szallasok"]
        ok = sum(1 for s in sz if s["eredmeny"] == "ok")
        hiba = sum(1 for s in sz if s["eredmeny"] == "hiba")
    inditasok = HELY / "adatok" / "inditasok_pc.csv"
    uj = not inditasok.exists()
    with open(inditasok, "a", encoding="utf-8", newline="") as f:
        if uj:
            f.write("nap;tipus;inditas_helyi;teendo\n")
        f.write(f"{nap};pc;{dt.datetime.now():%H:%M};mérés ({ok} rendben, {hiba} hiba, kilépési kód {meres.returncode})\n")
    # csak a saját fájljainkat töltjük fel (a gépen lehetnek régi, a repóból már törölt adatfájlok)
    fajlok = [f"adatok/napi/{nap}_gep.csv", f"adatok/naplo/{nap}_gep.json", "adatok/inditasok_pc.csv"]
    feltolt(fajlok, f"Napi mérés {nap} – a gépről ({ok}/{ok + hiba} rendben)",
            f"kész: {ok} rendben, {hiba} hiba, feltöltve")


if __name__ == "__main__":
    try:
        potlo() if "--potlo" in sys.argv[1:] else main()
    except Exception as e:
        log(f"HIBA: {type(e).__name__}: {e}")
        sys.exit(1)
