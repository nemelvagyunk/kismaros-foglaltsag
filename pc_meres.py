"""A gépről mért szállások napi mérése (szallasok.csv: hol=gep), körökben.

Ezek oldala a szerverközpontokból (pl. a GitHub gépeiről) jövő lekéréseket nem engedi át, otthoni
kapcsolatról viszont rendesen kiszolgál:
  - 8 RESnWEB-szállás (nethotelbooking.net robotszűrője, 2026-12-07 óta): Bérc, 3SIDE, LombTerasz,
    Moodhouse, Forest Chill, Vörösbegy, MÁK, Woodland;
  - 3 Rackhost-tárhelyű oldal (HTTP 403 a GitHubról, 2026-12-13 óta): Aligvárlak, Lombkabin, Tölgyudvar.
A többit a GitHub méri.

Körök (2026-12-18 óta, Attila döntése: „lassítsunk, de kérjük le az adatokat, ha tudjuk”):
A RESnWEB szűrője egy IP-címről csak nagyon kevés (böngészőtoken nélküli) lekérést enged; 6 perces
szünettel is csak minden második-harmadik ház ment át, egy magányos lekérés hosszabb csend után
viszont mindig. Ezért a RESnWEB-házakat egyenként, legalább RESNWEB_SZUNET_PERC percenként mérjük,
egész délelőtt. A szűrőt nem játsszuk ki (nem utánzunk böngészőt), csak ritkán kérdezünk.

Minden kör (python pc_meres.py, ugyanaz --potlo-val is):
  git pull → megnézi a mai gépes naplót (adatok/naplo/ÉÉÉÉ-HH-NN_gep.json) és a GitHub-naplót
  (…/ÉÉÉÉ-HH-NN.json), és leméri:
    - a gépes, nem RESnWEB szállások közül azokat, amelyek ma még nincsenek meg;
    - a GitHubon ma hibás szállásokat (a GitHub gépeit a tárhelyszűrők időnként kitiltják);
    - a ma még hiányzó RESnWEB-házak közül legfeljebb EGYET (előbb a ma még nem próbáltakat,
      aztán a legrégebben próbáltat), ha az utolsó RESnWEB-lekérés óta eltelt RESNWEB_SZUNET_PERC.
  → a mai _gep fájlokba írja (adatok/napi/ÉÉÉÉ-HH-NN_gep.csv, adatok/naplo/ÉÉÉÉ-HH-NN_gep.json):
    minden szállásnál "mert": "ÓÓ:PP"; hibánál "hiba", "probak", "utolso_proba"; a GitHub helyett
    mért szállásnál "github_helyett": true
  → egy sor az adatok/inditasok_pc.csv-ben → commit + push (csak a saját 3 fájlját).
  Ha nincs mit mérni, nem csinál semmit.

Feladatütemező (alvásból ébresztve, ha a gép ki volt kapcsolva, bekapcsoláskor):
  - „Kismaros RESnWEB meres”: 04:55 (az első kör);
  - „Kismaros potlo meres”: 05:30-tól 11:00-ig félóránként, majd 13, 15, 17, 19 és 21 órakor.
Egyszerre csak egy kör fut (zárfájl a TEMP-mappában). Ami estig sincs meg, azt másnap a potlas.py
pótolja. Részletes napló a gépen: pc_meres.log (nincs a repóban). 2026-12-13 előtt a gépes
fájlok neve ..._resnweb.csv / .json volt.
"""
import csv
import datetime as dt
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time
from zoneinfo import ZoneInfo

HELY = pathlib.Path(__file__).resolve().parent
NAPLO = HELY / "pc_meres.log"
ZAR = pathlib.Path(tempfile.gettempdir()) / "kismaros_pc_meres.lock"
ABLAK_NELKUL = 0x08000000 if os.name == "nt" else 0  # ne villanjon fel konzolablak
RESNWEB_SZUNET_PERC = 20  # két RESnWEB-lekérés között legalább ennyi perc (a körök félóránként jönnek)
TZ = ZoneInfo("Europe/Budapest")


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


def ebren_tart(be):
    """Windows: amíg a kör fut, a gép ne aludjon vissza (utána újra aludhat)."""
    if os.name != "nt":
        return
    try:
        import ctypes
        ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
        ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if be else 0))
    except Exception:
        pass


def git_pull():
    # alvásból ébredés után a hálózat néha csak fél perc múlva áll fel
    for _ in range(6):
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


def olvas_json(p):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def kor():
    most = dt.datetime.now(TZ)
    nap = most.date().isoformat()
    ido = most.strftime("%H:%M")
    log(f"--- kör ({nap} {ido})")
    git_pull()
    sorok = list(csv.DictReader(open(HELY / "szallasok.csv", encoding="utf-8"), delimiter=";"))
    sorrend = [r["id"] for r in sorok]
    adat = {r["id"]: r for r in sorok}
    gep_ids = [r["id"] for r in sorok if (r.get("hol") or "github") == "gep"]
    resnweb_ids = [i for i in gep_ids if adat[i]["motor"] == "resnweb"]

    gep_naplo = HELY / "adatok" / "naplo" / f"{nap}_gep.json"
    gep_csv = HELY / "adatok" / "napi" / f"{nap}_gep.csv"
    gep = olvas_json(gep_naplo) or {"meres_nap": nap, "elso_ej": (most.date() + dt.timedelta(days=1)).isoformat(),
                                    "napok": 60, "szallasok": []}
    bej = {s["id"]: s for s in gep["szallasok"]}
    kesz = {i for i, s in bej.items() if s["eredmeny"] == "ok"}
    gh = olvas_json(HELY / "adatok" / "naplo" / f"{nap}.json")
    gh_hibas = [s["id"] for s in (gh or {}).get("szallasok", []) if s["eredmeny"] == "hiba"]

    merendo = [i for i in gep_ids if i not in resnweb_ids and i not in kesz]
    merendo += [i for i in gh_hibas if i not in kesz and i not in merendo]
    hianyzo_rw = [i for i in resnweb_ids if i not in kesz]
    utolso_rw = gep.get("utolso_resnweb")
    rw_mehet = True
    if utolso_rw:
        eltelt = (most - dt.datetime.fromisoformat(utolso_rw)).total_seconds() / 60
        rw_mehet = eltelt >= RESNWEB_SZUNET_PERC
    valasztott_rw = None
    if hianyzo_rw and rw_mehet:
        # előbb a ma még nem próbáltak (a szallasok.csv sorrendjében), aztán a legrégebben próbált
        valasztott_rw = min(hianyzo_rw, key=lambda i: (i in bej, bej.get(i, {}).get("utolso_proba", ""),
                                                       sorrend.index(i)))
        merendo.append(valasztott_rw)
    if not merendo:
        log("nincs mit mérni" + (f" (RESnWEB: még {len(hianyzo_rw)} hiányzik, "
                                  f"de az utolsó lekérés óta nem telt el {RESNWEB_SZUNET_PERC} perc)"
                                  if hianyzo_rw else ""))
        return
    log("mérendő: " + ", ".join(adat[i]["nev"] for i in merendo))

    tmp = tempfile.mkdtemp(prefix="kismaros_kor_")
    try:
        fut(sys.executable, "futtat.py", "--napok", "60", "--csak", ",".join(merendo),
            "--kimenet", tmp, ellenoriz=False)
        uj = olvas_json(pathlib.Path(tmp) / "naplo" / f"{nap}.json")
        if not uj:
            raise RuntimeError("a mérés nem írt naplót")
        uj = {s["id"]: s for s in uj["szallasok"]}
        uj_csv = pathlib.Path(tmp) / "napi" / f"{nap}.csv"
        uj_sorok = list(csv.reader(open(uj_csv, encoding="utf-8"), delimiter=";"))[1:] if uj_csv.exists() else []
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    if valasztott_rw:
        gep["utolso_resnweb"] = dt.datetime.now(TZ).isoformat(timespec="seconds")
    ok_most = [i for i in merendo if uj.get(i, {}).get("eredmeny") == "ok"]
    hiba_most = [i for i in merendo if i not in ok_most]

    # napi CSV: a régi sorok + az újonnan rendben mértek
    fejlec = ["meres_nap", "szallas_id", "szallas", "ej", "allapot", "nyers"]
    regi = list(csv.reader(open(gep_csv, encoding="utf-8"), delimiter=";"))[1:] if gep_csv.exists() else []
    osszes = [r for r in regi if r[1] not in ok_most] + [r for r in uj_sorok if r[1] in ok_most]
    osszes.sort(key=lambda r: (sorrend.index(r[1]) if r[1] in sorrend else 999, r[3]))
    gep_csv.parent.mkdir(parents=True, exist_ok=True)
    with open(gep_csv, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(fejlec)
        w.writerows(osszes)

    # napló: szállásonként egy bejegyzés
    for i in merendo:
        regi_b = bej.get(i, {})
        b = dict(uj.get(i) or {"id": i, "szallas": adat[i]["nev"], "motor": adat[i]["motor"],
                               "eredmeny": "hiba", "hiba": "a mérés nem adott eredményt"})
        b["probak"] = regi_b.get("probak", 0) + 1
        if i not in gep_ids:
            b["github_helyett"] = True
        if b["eredmeny"] == "ok":
            b["mert"] = ido
            b.pop("utolso_proba", None)
            if regi_b.get("hiba"):
                b["elso_hiba"] = regi_b.get("elso_hiba") or regi_b["hiba"]
        else:
            b["utolso_proba"] = ido
            if regi_b.get("elso_hiba"):
                b["elso_hiba"] = regi_b["elso_hiba"]
        bej[i] = b
    gep["szallasok"] = sorted(bej.values(), key=lambda s: sorrend.index(s["id"]) if s["id"] in sorrend else 999)
    gep_naplo.parent.mkdir(parents=True, exist_ok=True)
    gep_naplo.write_text(json.dumps(gep, ensure_ascii=False, indent=1), encoding="utf-8")

    nev = lambda ids: ", ".join(adat[i]["nev"] for i in ids)
    rw_kesz = sum(1 for i in resnweb_ids if bej.get(i, {}).get("eredmeny") == "ok")
    inditasok = HELY / "adatok" / "inditasok_pc.csv"
    uj_fajl = not inditasok.exists()
    with open(inditasok, "a", encoding="utf-8", newline="") as f:
        if uj_fajl:
            f.write("nap;tipus;inditas_helyi;teendo\n")
        f.write(f"{nap};pc-kor;{ido};mérve: {len(ok_most)} rendben"
                + (f" ({nev(ok_most)})" if ok_most else "")
                + (f", {len(hiba_most)} hiba ({nev(hiba_most)})" if hiba_most else "")
                + f"; RESnWEB ma eddig {rw_kesz}/{len(resnweb_ids)}\n")
    feltolt([f"adatok/napi/{nap}_gep.csv", f"adatok/naplo/{nap}_gep.json", "adatok/inditasok_pc.csv"],
            f"Gépes kör {nap} {ido}: {len(ok_most)}/{len(merendo)} rendben (RESnWEB {rw_kesz}/{len(resnweb_ids)})",
            f"kör kész: {len(ok_most)} rendben, {len(hiba_most)} hiba, RESnWEB {rw_kesz}/{len(resnweb_ids)}, feltöltve")


def main():
    # egyszerre csak egy kör fusson (ha a gép reggel ki volt kapcsolva, bekapcsoláskor több indul)
    try:
        if ZAR.exists() and time.time() - ZAR.stat().st_mtime > 2 * 3600:
            ZAR.unlink()  # beragadt zár
        fd = os.open(ZAR, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        log("egy másik kör éppen fut – kihagyva")
        return
    ebren_tart(True)
    try:
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        kor()
    finally:
        ebren_tart(False)
        try:
            ZAR.unlink()
        except OSError:
            pass


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        log(f"HIBA: {type(e).__name__}: {e}")
        sys.exit(1)
