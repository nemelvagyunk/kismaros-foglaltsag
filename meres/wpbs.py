"""WP Booking System (wpbs) naptár.

Az oldalon lévő .wpbs-container data-* attribútumaival az admin-ajax.php-ról
(action=wpbs_refresh_calendar) havonta lekérhető a naptár HTML-je. Minden nap egy
wpbs-legend-item-<id> osztályt kap; az id jelentését a jelmagyarázat neve adja meg,
a ki- és bejelentkezési (changeover) id-ket a konténer attribútumai.
"""
import datetime as dt
import re
import unicodedata

from .kozos import FOGLALT, ISMERETLEN, SZABAD, ZARVA, Munkamenet, honapok

KONTENER = re.compile(r"<div[^>]*class=\"wpbs-container[^\"]*\"([^>]*)>")
NAP = re.compile(r"<div class=\"wpbs-date ([^\"]*)\"([^>]*)>")
# egy jel: ikon (…-icon-<id>), majd a neve, úgy, hogy közben nem kezdődik újabb ikon
# (az ikonon belüli …-icon-color osztály nem számít új ikonnak)
JELMAGYARAZAT = re.compile(r"wpbs-legend-item-icon-(\d+)\b[^>]*>(?:(?!wpbs-legend-item-icon-\d).)*?"
                           r"wpbs-legend-item-name\b[^>]*>\s*([^<]*?)\s*<", re.S)
# a jelmagyarázat doboza (a naptár napjain is vannak wpbs-legend-item-… osztályok, azokat kihagyjuk)
JELMAGYARAZAT_DOBOZ = re.compile(r"class=\"wpbs-legend[\" ]")

# A WP Booking System alapértelmezett jelei (a bővítmény telepítéskor így hozza létre őket: 1 Elérhető,
# 2 Foglalt, 3–4 ki- és bejelentkezés). Ha egy oldal jelmagyarázatából egy jel neve nem olvasható ki,
# ezek számítanak. A Medvetalp oldalán 2026-12-05 óta nem olvasható a jelmagyarázat; 12-01 és 12-04
# között még igen, és ott is 1 = Elérhető, 2 = Foglalt volt.
ALAPJELEK = {"1": SZABAD, "2": FOGLALT}


def _jelmagyarazat(html):
    """A jelmagyarázat: {jel id: név} (csak a nem üres nevek)."""
    m = JELMAGYARAZAT_DOBOZ.search(html)
    return {k: v.strip() for k, v in JELMAGYARAZAT.findall(html[m.start():] if m else html) if v.strip()}


def _ekezet_nelkul(s):
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")


def _jelentes(nev):
    n = _ekezet_nelkul(nev)
    if any(k in n for k in ("nem foglalhato", "nem elerheto", "zarva", "lezarva", "closed", "unavailable")):
        return ZARVA
    if any(k in n for k in ("foglalt", "booked", "lefoglal", "foglalas alatt", "fugg", "pending", "erkezes", "arrival", "check-in")):
        return FOGLALT
    if any(k in n for k in ("tavozas", "departure", "check-out")):
        return SZABAD
    if any(k in n for k in ("elerheto", "szabad", "available", "foglalhato")):
        return SZABAD
    return ISMERETLEN


def mer(url, kezdo, napok):
    s = Munkamenet(referer=url)
    oldal = s.get(url)
    attr = None
    for k in KONTENER.findall(oldal):
        a = dict(re.findall(r"data-([a-z_]+)=\"([^\"]*)\"", k))
        if a.get("id"):
            attr = a
            break
    if not attr:
        raise RuntimeError("nem található WP Booking System naptár az oldalon")
    jelek = _jelmagyarazat(oldal)
    alap = re.match(r"(https?://[^/]+)", url).group(1).replace("http://", "https://")
    nyers = {}
    for y, m in honapok(kezdo, napok):
        adat = dict(attr)
        adat.update({"action": "wpbs_refresh_calendar", "current_month": str(m),
                     "current_year": str(y), "months_to_show": "1"})
        html = s.post(alap + "/wp-admin/admin-ajax.php", adat, referer=url)
        # ha az oldalon nincs (olvasható) jelmagyarázat, a havi válaszban is keressük
        for k, v in _jelmagyarazat(html).items():
            jelek.setdefault(k, v)
        for cls, a in NAP.findall(html):
            if "wpbs-gap" in cls:
                continue
            d = dict(re.findall(r"data-([a-z]+)=\"([^\"]*)\"", a))
            try:
                nap = dt.date(int(d["year"]), int(d["month"]), int(d["day"]))
            except (KeyError, ValueError):
                continue
            nyers[nap] = re.findall(r"wpbs-legend-item-(\d+)", cls)
    jelentes = {k: _jelentes(v) for k, v in jelek.items()}
    if attr.get("changeover_start"):
        jelentes[attr["changeover_start"]] = FOGLALT
    if attr.get("changeover_end"):
        jelentes[attr["changeover_end"]] = SZABAD
    hasznalt = {x for ids in nyers.values() for x in ids}
    alapbol = [k for k in ALAPJELEK if k not in jelentes and k in hasznalt]
    for k in alapbol:
        jelentes[k] = ALAPJELEK[k]
    if alapbol:
        print(f"     wpbs: a(z) {', '.join(alapbol)} jel neve nem olvasható, a WP Booking System alapjelei "
              f"számítanak ({', '.join(f'{k} = {ALAPJELEK[k]}' for k in alapbol)})", flush=True)
    eredmeny = []
    for i in range(napok):
        nap = kezdo + dt.timedelta(days=i)
        ids = nyers.get(nap)
        if not ids:
            eredmeny.append((nap, ISMERETLEN, "nincs adat"))
            continue
        # osztott napnál (két jel) az éjre a második (délutáni) fél számít
        a = jelentes.get(ids[-1], ISMERETLEN)
        nevek = "+".join(f"{x}:{jelek.get(x, '?')}" for x in ids)
        eredmeny.append((nap, a, nevek))
    return eredmeny
