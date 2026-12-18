"""Napi foglaltságmérés.

Minden mérhető szállásnál lekéri a következő N éjszaka (alapból 60) állapotát, a mérés
napját követő éjtől kezdve (az aznapi éjt kihagyjuk: az aznapi foglalást van, ahol
engedik, van, ahol nem),
és egy napi pillanatképet ír: adatok/napi/ÉÉÉÉ-HH-NN.csv
  meres_nap;szallas_id;szallas;ej;allapot;nyers
ahol az "ej" az az éjszaka, amely azon a napon kezdődik.
A futás összesítője: adatok/naplo/ÉÉÉÉ-HH-NN.json és (GitHubon) a job summary.

Használat:  python futtat.py [--napok 60] [--csak 1,6,8] [--hol github|gep] [--utotag _gep]
                              [--motor resnweb] [--kihagy-motor resnweb] [--ujraprobal 5]
A --ujraprobal N kapcsolóval az átmeneti hiba (HTTP 403 / 429, robotszűrő-ellenőrzés, időtúllépés)
miatt kimaradt szállásokat N perc múlva még egyszer megpróbálja (a gép --ujraprobal 5-tel fut).
Néhány szállás oldala a szerverközpontokból (pl. a GitHub gépeiről) jövő lekéréseket nem
engedi át, otthoni kapcsolatról viszont rendesen kiszolgál: ezeket Attila gépe méri
(pc_meres.py). Hogy melyiket ki méri, a szallasok.csv 'hol' oszlopa mondja meg (github / gep).
A GitHub --hol github, a gép --hol gep --utotag _gep kapcsolókkal fut (külön fájlba:
adatok/napi/ÉÉÉÉ-HH-NN_gep.csv; 2026-12-13 előtt ennek neve ÉÉÉÉ-HH-NN_resnweb.csv volt).
"""
import argparse
import csv
import datetime as dt
import json
import os
import sys
import time
import traceback
from zoneinfo import ZoneInfo

from meres import appartman, egyedi, mphb, previo, resnweb, wpbc, wpbs
from meres.kozos import FOGLALT, ISMERETLEN, RESZBEN, SZABAD, ZARVA

ADAPTEREK = {
    "resnweb": lambda sor, kezdo, napok: resnweb.mer(sor["param"], kezdo, napok, int(sor["egysegek"] or 1)),
    "wpbc": lambda sor, kezdo, napok: wpbc.mer(sor["url"], kezdo, napok),
    "wpbs": lambda sor, kezdo, napok: wpbs.mer(sor["url"], kezdo, napok),
    "appartman": lambda sor, kezdo, napok: appartman.mer(sor["param"], kezdo, napok),
    "previo": lambda sor, kezdo, napok: previo.mer(sor["param"], kezdo, napok),
    "mphb": lambda sor, kezdo, napok: mphb.mer(sor["url"], kezdo, napok, sor["param"] or None),
    "ahazxml": lambda sor, kezdo, napok: egyedi.ahazxml(sor["param"], kezdo, napok),
    "cozystay": lambda sor, kezdo, napok: egyedi.cozystay(sor["url"], kezdo, napok),
    "vadlesen": lambda sor, kezdo, napok: egyedi.vadlesen(sor["param"], kezdo, napok),
    "mesebeli": lambda sor, kezdo, napok: egyedi.mesebeli(sor["url"], kezdo, napok, sor["param"] or None),
    "dopbsp": lambda sor, kezdo, napok: egyedi.dopbsp(sor["url"], kezdo, napok, sor["param"] or "1"),
}


# Átmeneti (később valószínűleg átmenő) hibák: tiltás / túl sok kérés, robotszűrő-ellenőrzés
# (üres vagy nem JSON válasz, hiányzó naptár), időtúllépés, hálózati hiba.
ATMENETI = ("HTTP Error 403", "HTTP Error 429", "HTTP Error 5", "JSONDecodeError", "robotszűr",
            "nem adott adatot", "nem található", "nem jött meg", "timed out", "URLError",
            "RemoteDisconnected", "ConnectionReset", "TimeoutError")


def ujraprobalhato(hiba):
    return any(k in hiba for k in ATMENETI)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--napok", type=int, default=60)
    ap.add_argument("--csak", default="", help="vesszővel elválasztott szállás-id-k")
    ap.add_argument("--kimenet", default="adatok")
    ap.add_argument("--motor", default="", help="csak ezek a foglalómotorok (vesszővel)")
    ap.add_argument("--kihagy-motor", default="", help="ezeket a foglalómotorokat kihagyja (vesszővel)")
    ap.add_argument("--utotag", default="", help="a kimeneti fájlnév utótagja, pl. _gep")
    ap.add_argument("--hol", default="", help="csak a szallasok.csv 'hol' oszlopa szerinti szállások (github / gep)")
    ap.add_argument("--ujraprobal", type=float, default=0,
                    help="az átmeneti hiba (403/429, robotszűrő, időtúllépés) miatt kimaradt szállásokat "
                         "ennyi perc múlva még egyszer megpróbálja (0 = nem)")
    args = ap.parse_args()

    ma = dt.datetime.now(ZoneInfo("Europe/Budapest")).date()
    kezdo = ma + dt.timedelta(days=1)
    csak = {x.strip() for x in args.csak.split(",") if x.strip()}
    csak_motor = {x.strip() for x in args.motor.split(",") if x.strip()}
    kihagy_motor = {x.strip() for x in args.kihagy_motor.split(",") if x.strip()}
    sorok = list(csv.DictReader(open("szallasok.csv", encoding="utf-8"), delimiter=";"))

    os.makedirs(os.path.join(args.kimenet, "napi"), exist_ok=True)
    os.makedirs(os.path.join(args.kimenet, "naplo"), exist_ok=True)

    def mer_egy(sor):
        """Egy szállás mérése: (sorok, naplóbejegyzés)."""
        motor = sor["motor"]
        t0 = time.time()
        try:
            napok = ADAPTEREK[motor](sor, kezdo, args.napok)
        except Exception as e:
            print(f"HIBA {sor['id']:>3} {sor['nev'][:32]:32} {motor:8} {type(e).__name__}: {e}", flush=True)
            traceback.print_exc(limit=1)
            return [], {"id": sor["id"], "szallas": sor["nev"], "motor": motor, "eredmeny": "hiba",
                        "hiba": f"{type(e).__name__}: {e}"[:300]}
        sorok_ki = [[ma.isoformat(), sor["id"], sor["nev"], nap.isoformat(), allapot, nyers]
                    for nap, allapot, nyers in napok]
        db = {a: sum(1 for _, x, _ in napok if x == a) for a in (FOGLALT, SZABAD, ZARVA, RESZBEN, ISMERETLEN)}
        db14 = sum(1 for n, x, _ in napok if x == FOGLALT and (n - kezdo).days < 14)
        print(f"OK   {sor['id']:>3} {sor['nev'][:32]:32} {motor:8} foglalt {db[FOGLALT]:>2}/{len(napok)} "
              f"(14 nap: {db14}) részben {db[RESZBEN]} zárva {db[ZARVA]} ismeretlen {db[ISMERETLEN]}", flush=True)
        return sorok_ki, {"id": sor["id"], "szallas": sor["nev"], "motor": motor, "eredmeny": "ok",
                          "napok": len(napok), "foglalt_14": db14, **db, "ido_s": round(time.time() - t0, 1)}

    mert = []          # a mérendő szállások, a szallasok.csv sorrendjében
    eredmeny = {}      # id -> (sorok, naplóbejegyzés)
    for sor in sorok:
        if csak and sor["id"] not in csak:
            continue
        motor = sor["motor"]
        if (csak_motor and motor not in csak_motor) or motor in kihagy_motor:
            continue
        if args.hol and (sor.get("hol") or "github") != args.hol:
            continue
        mert.append(sor)
        if motor not in ADAPTEREK:
            eredmeny[sor["id"]] = ([], {"id": sor["id"], "szallas": sor["nev"], "motor": motor,
                                        "eredmeny": "nincs bekötve"})
            continue
        eredmeny[sor["id"]] = mer_egy(sor)
        time.sleep(1)

    # Második kör: ami sebességkorlát, robotszűrő vagy időtúllépés miatt maradt ki, azt
    # pár perc szünet után még egyszer, egyenként megpróbáljuk (2026-12-14 óta a RESnWEB
    # szűrője a hajnali sorozat végén lévő szállásokat 403-mal utasítja el).
    ujra = [sor for sor in mert if eredmeny[sor["id"]][1]["eredmeny"] == "hiba"
            and ujraprobalhato(eredmeny[sor["id"]][1]["hiba"])]
    if ujra and args.ujraprobal > 0:
        print(f"{len(ujra)} szállás átmeneti hiba miatt kimaradt; {args.ujraprobal:g} perc múlva újrapróbálom: "
              + ", ".join(s["nev"] for s in ujra), flush=True)
        time.sleep(args.ujraprobal * 60)
        for sor in ujra:
            elso_hiba = eredmeny[sor["id"]][1]["hiba"]
            sorok_ki, bejegyzes = mer_egy(sor)
            bejegyzes["ujraprobalva"] = True
            bejegyzes["elso_hiba"] = elso_hiba
            eredmeny[sor["id"]] = (sorok_ki, bejegyzes)

    kimenet = [r for sor in mert for r in eredmeny[sor["id"]][0]]
    naplo = [eredmeny[sor["id"]][1] for sor in mert]

    fajl = os.path.join(args.kimenet, "napi", f"{ma.isoformat()}{args.utotag}.csv")
    with open(fajl, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["meres_nap", "szallas_id", "szallas", "ej", "allapot", "nyers"])
        w.writerows(kimenet)
    json.dump({"meres_nap": ma.isoformat(), "elso_ej": kezdo.isoformat(), "napok": args.napok, "szallasok": naplo},
              open(os.path.join(args.kimenet, "naplo", f"{ma.isoformat()}{args.utotag}.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    ok = [n for n in naplo if n["eredmeny"] == "ok"]
    hiba = [n for n in naplo if n["eredmeny"] == "hiba"]
    sor_md = ["| Szállás | Motor | Foglalt éj (60 nap) | Foglalt éj (14 nap) | Részben | Zárva | Ismeretlen | Eredmény |",
              "|---|---|---|---|---|---|---|---|"]
    for n in naplo:
        if n["eredmeny"] == "nincs bekötve":
            continue
        if n["eredmeny"] == "ok":
            sor_md.append(f"| {n['szallas']} | {n['motor']} | {n[FOGLALT]}/{n['napok']} | {n['foglalt_14']}/14 | "
                          f"{n[RESZBEN]} | {n[ZARVA]} | {n[ISMERETLEN]} | ok{' (2. körben)' if n.get('ujraprobalva') else ''} |")
        else:
            sor_md.append(f"| {n['szallas']} | {n['motor']} | – | – | – | – | – | HIBA: {n['hiba'][:80]} |")
    osszeg = (f"**Mérés {ma.isoformat()}: {len(ok)} szállás rendben, {len(hiba)} hiba, "
              f"{sum(1 for n in naplo if n['eredmeny'] == 'nincs bekötve')} még nincs bekötve.**\n\n" + "\n".join(sor_md) + "\n")
    print(osszeg)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8").write(osszeg)
    if not ok:
        sys.exit(1)


if __name__ == "__main__":
    main()
