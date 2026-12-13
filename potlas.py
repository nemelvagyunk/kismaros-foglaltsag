"""Hiányzó napi mérések pótlása – a bevett módszer (Attila döntése, 2026-12-13).

Ha egy szállás mérése egy nap hibás volt vagy elmaradt, az adatsor folytonossága kedvéért az
aznapi pillanatképét pótoljuk, és pótoltként jelöljük (NEM mért adat):
  - az éjek állapota a szállás legutóbbi sikeres (valódi) méréséből;
  - azokat az éjeket, amelyek abból kilógnak (az ablak vége), a hiány utáni első sikeres
    mérésből vesszük; ha ilyen még nincs, „ismeretlen”.
Csak a már lezárt napokat pótoljuk (a mainál korábbiakat), mert a gép a mai mérést később
még pótolhatja.

A pótolt sorok külön fájlba kerülnek: adatok/napi/ÉÉÉÉ-HH-NN_potolt.csv és
adatok/naplo/ÉÉÉÉ-HH-NN_potolt.json. A CSV „nyers” oszlopa: potolt:<forrás nap>|<eredeti nyers>,
a naplóban "potolt": true és "eredmeny": "potolt". A szkript minden futáskor az összes
_potolt fájlt újraszámolja a valódi mérésekből, így egy később beérkező mérés a pótlást is
pontosítja. A 2026-12-05 és 12-06 kézzel pótolt _resnweb fájljait meghagyja.

Használat:  python potlas.py [--kezdo 2026-12-01]
A napi GitHub-mérés végén magától lefut.
"""
import argparse
import csv
import datetime as dt
import glob
import json
import os
from collections import defaultdict
from zoneinfo import ZoneInfo

FEJ = ["meres_nap", "szallas_id", "szallas", "ej", "allapot", "nyers"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kezdo", default="2026-12-01", help="az adatsor első napja")
    ap.add_argument("--napok", type=int, default=60)
    ap.add_argument("--adatok", default="adatok")
    args = ap.parse_args()

    kezdo = dt.date.fromisoformat(args.kezdo)
    ma = dt.datetime.now(ZoneInfo("Europe/Budapest")).date()
    szallasok = {r["id"]: r["nev"] for r in csv.DictReader(open("szallasok.csv", encoding="utf-8"), delimiter=";")}
    motor = {r["id"]: r["motor"] for r in csv.DictReader(open("szallasok.csv", encoding="utf-8"), delimiter=";")}

    # a régi _potolt fájlokat töröljük, mindig a valódi mérésekből számolunk újra
    for f in glob.glob(os.path.join(args.adatok, "napi", "*_potolt.csv")) + \
             glob.glob(os.path.join(args.adatok, "naplo", "*_potolt.json")):
        os.remove(f)

    valodi = defaultdict(dict)     # (szallas_id) -> {meres_nap: {ej: (allapot, nyers)}}
    van = set()                    # (szallas_id, meres_nap), amire már van sor (valódi vagy kézi pótlás)
    for f in sorted(glob.glob(os.path.join(args.adatok, "napi", "*.csv"))):
        for r in csv.DictReader(open(f, encoding="utf-8"), delimiter=";"):
            nap = dt.date.fromisoformat(r["meres_nap"])
            van.add((r["szallas_id"], nap))
            if not r["nyers"].startswith("potolt:"):
                valodi[r["szallas_id"]].setdefault(nap, {})[r["ej"]] = (r["allapot"], r["nyers"])

    potolt = defaultdict(list)     # meres_nap -> sorok
    naplo = defaultdict(list)
    nap = kezdo
    while nap < ma:
        for sid, nev in szallasok.items():
            if (sid, nap) in van:
                continue
            elotte = [d for d in valodi[sid] if d < nap]
            utana = [d for d in valodi[sid] if d > nap]
            if not elotte:
                continue      # nincs miből pótolni
            forras_e = max(elotte)
            forras_u = min(utana) if utana else None
            db = defaultdict(int)
            for i in range(args.napok):
                ej = (nap + dt.timedelta(days=1 + i)).isoformat()
                if ej in valodi[sid][forras_e]:
                    (allapot, ny), forras = valodi[sid][forras_e][ej], forras_e
                elif forras_u and ej in valodi[sid][forras_u]:
                    (allapot, ny), forras = valodi[sid][forras_u][ej], forras_u
                else:
                    allapot, ny, forras = "ismeretlen", "", None
                db[allapot] += 1
                potolt[nap].append([nap.isoformat(), sid, nev, ej, allapot,
                                    f"potolt:{forras.isoformat() if forras else '-'}" + (f"|{ny}" if ny else "")])
            naplo[nap].append({"id": sid, "szallas": nev, "motor": motor[sid], "eredmeny": "potolt",
                               "forras_elotte": forras_e.isoformat(),
                               "forras_utana": forras_u.isoformat() if forras_u else None,
                               "napok": args.napok, **db})
        nap += dt.timedelta(days=1)

    for nap, sorok in sorted(potolt.items()):
        with open(os.path.join(args.adatok, "napi", f"{nap.isoformat()}_potolt.csv"), "w",
                  encoding="utf-8", newline="") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(FEJ)
            w.writerows(sorok)
        json.dump({"meres_nap": nap.isoformat(), "elso_ej": (nap + dt.timedelta(days=1)).isoformat(),
                   "napok": args.napok, "potolt": True,
                   "megjegyzes": "NEM mért adat: a szállás mérése ezen a napon hibás volt vagy elmaradt. "
                                 "Az éjek a legutóbbi sikeres mérésből, az ablakon túliak a következő sikeres "
                                 "mérésből (ha van), különben ismeretlen. Lásd potlas.py.",
                   "szallasok": naplo[nap]},
                  open(os.path.join(args.adatok, "naplo", f"{nap.isoformat()}_potolt.json"), "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
        print(f"{nap}: pótolva {', '.join(n['szallas'] for n in naplo[nap])}")
    if not potolt:
        print("nincs pótolandó nap")


if __name__ == "__main__":
    main()
