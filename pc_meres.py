"""A gépről mért szállások napi mérése (szallasok.csv: hol=gep).

Ezek oldala a szerverközpontokból (pl. a GitHub gépeiről) jövő lekéréseket nem engedi át, otthoni
kapcsolatról viszont rendesen kiszolgál:
  - 8 RESnWEB-szállás (nethotelbooking.net robotszűrője, 2026-12-07 óta): Bérc, 3SIDE, LombTerasz,
    Moodhouse, Forest Chill, Vörösbegy, MÁK, Woodland;
  - 3 Rackhost-tárhelyű oldal (HTTP 403 a GitHubról, 2026-12-13 óta): Aligvárlak, Lombkabin, Tölgyudvar.
A többit a GitHub méri.

A Windows Feladatütemező indítja naponta 04:55-kor („Kismaros RESnWEB meres”), és ehhez a gépet
alvó módból fel is ébreszti; ha a gép teljesen ki van kapcsolva, bekapcsolás után fut le. Lépések:
  git pull → ha ma még nincs gépes mérés: python futtat.py --hol gep --utotag _gep --ujraprobal 5
  (a RESnWEB-házak között 75 mp szünettel; a 403-at kapottakat 5 perc múlva még egyszer; ~15–25 perc)
  → adatok/napi/ÉÉÉÉ-HH-NN_gep.csv, adatok/naplo/ÉÉÉÉ-HH-NN_gep.json
  (2026-12-13 előtt: ..._resnweb.csv / .json)
  → egy sor az adatok/inditasok_pc.csv-ben → commit + push a GitHubra.
Részletes napló a gépen: pc_meres.log (nincs a repóban).
Kézi futtatás: python pc_meres.py
"""
import datetime as dt
import json
import os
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


def main():
    nap = dt.datetime.now(ZoneInfo("Europe/Budapest")).date().isoformat()
    naplo_fajl = HELY / "adatok" / "naplo" / f"{nap}_gep.json"
    log(f"--- indulás ({nap})")
    # alvásból ébredés után a hálózat néha csak fél perc múlva áll fel
    for kiserlet in range(6):
        if fut("git", "pull", "--rebase", "--quiet", ellenoriz=False).returncode == 0:
            break
        time.sleep(20)
    else:
        raise RuntimeError("a git pull 2 percig sem sikerült (nincs hálózat?)")
    if naplo_fajl.exists():
        log("a mai gépes mérés már megvan, kihagyva")
        return
    # --ujraprobal 5: ami a hajnali sorozatban 403/429-et kap (RESnWEB-sebességkorlát), azt
    # 5 perc múlva még egyszer megpróbáljuk
    meres = fut(sys.executable, "futtat.py", "--napok", "60", "--hol", "gep", "--utotag", "_gep",
                "--ujraprobal", "5", ellenoriz=False)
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
    fut("git", "add", "--", *[f for f in fajlok if (HELY / f).exists()])
    fut("git", "commit", "--quiet", "-m", f"Napi mérés {nap} – a gépről ({ok}/{ok + hiba} rendben)")
    for _ in range(2):
        fut("git", "pull", "--rebase", "--quiet")
        if fut("git", "push", "--quiet", ellenoriz=False).returncode == 0:
            log(f"kész: {ok} rendben, {hiba} hiba, feltöltve")
            return
    raise RuntimeError("a feltöltés (git push) nem sikerült")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        log(f"HIBA: {type(e).__name__}: {e}")
        sys.exit(1)
