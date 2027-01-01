"""IDEIGLENES próba (a javítás ágán): a WP Booking System szállásokat egyszer lekéri, és ugyanazokon a
válaszokon összeveti a régi (main) és az új wpbs.py eredményét. Minden kérés csak egyszer megy ki."""
import csv, datetime as dt, re, sys, collections
from zoneinfo import ZoneInfo
sys.path.insert(0, ".")
from meres import kozos, wpbs, wpbs_regi

TAR = {}
class Tarolo(kozos.Munkamenet):
    def get(self, url, timeout=40):
        k = ("GET", url)
        if k not in TAR: TAR[k] = super().get(url, timeout)
        return TAR[k]
    def post(self, url, adat, referer=None, timeout=60):
        k = ("POST", url, tuple(sorted(adat.items())))
        if k not in TAR: TAR[k] = super().post(url, adat, referer, timeout)
        return TAR[k]
wpbs.Munkamenet = wpbs_regi.Munkamenet = Tarolo

kezdo = dt.datetime.now(ZoneInfo("Europe/Budapest")).date() + dt.timedelta(days=1)
sorok = [r for r in csv.DictReader(open("szallasok.csv", encoding="utf-8"), delimiter=";") if r["motor"] == "wpbs"]
for r in sorok:
    print(f"=== {r['id']} {r['nev']} {r['url']}")
    try:
        uj = wpbs.mer(r["url"], kezdo, 60)
    except Exception as e:
        print("   HIBA:", type(e).__name__, e); continue
    regi = wpbs_regi.mer(r["url"], kezdo, 60)
    u = collections.Counter(a for _, a, _ in uj); g = collections.Counter(a for _, a, _ in regi)
    elter = [(n, ga, ua, ny) for (n, ua, ny), (_, ga, _) in zip(uj, regi) if ua != ga]
    print("   régi:", dict(g)); print("   új:  ", dict(u))
    print("   eltérő éjek:", len(elter), collections.Counter((a, b) for _, a, b, _ in elter))
    print("   nyers jelek:", dict(collections.Counter(ny for _, _, ny in uj)))
    print("   eltérő nyers jelölés (régi -> új):", dict(collections.Counter((a[2], b[2]) for a, b in zip(regi, uj) if a[2] != b[2])))
    oldal = TAR[("GET", r["url"])]
    print("   jelmagyarázat-doboz az oldalon:", bool(wpbs.JELMAGYARAZAT_DOBOZ.search(oldal)),
          "| 'legend-item-name' db:", oldal.count("legend-item-name"), "| 'wpbs-legend' db:", oldal.count("wpbs-legend"))
    if r["id"] == "15":
        for m in list(re.finditer(r"legend", oldal))[:3]:
            print("   --- részlet:", re.sub(r"\s+", " ", oldal[max(0, m.start()-200):m.start()+300]))
        ajax = [v for k, v in TAR.items() if k[0] == "POST" and r["url"].split("/")[2] in k[1]]
        if ajax:
            print("   havi válasz: 'legend-item-name' db:", ajax[0].count("legend-item-name"), "hossz:", len(ajax[0]))
            i = ajax[0].find("legend-item-name"); print("   havi részlet:", re.sub(r"\s+", " ", ajax[0][max(0,i-300):i+200]) if i >= 0 else "-")
