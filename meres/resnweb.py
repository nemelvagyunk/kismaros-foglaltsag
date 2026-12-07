"""RESnWEB (nethotelbooking.net) naptár.

A szálláshely oldala (nethotelbooking.net/hotels/<slug>/) munkamenet-azonosítót (sid) és
szállodaazonosítót ad; a naptár havonta a /ajax/booking/index végpontról, a get_events
metódussal tölti a napokat. A "closed" listában lévő nap = az az éj nem foglalható.
Több egységes helynél (pl. Maroska) a naptár a hely egészére szól: "closed" = minden egység
foglalt; ha a nap szerepel a listán, de korlátozás nélkül, akkor van foglalt egység, de nem mind.

A nethotelbooking.net 2026. 11. 26. óta robotszűrőt (AWS WAF) tett az oldal elé, amely a
szerverközpontokból (pl. a GitHub gépeiről) jövő lekéréseket nem engedi át; 2026. 12. 05. óta
a böngészőt sem. A szűrőt nem játsszuk ki: ezt a 8 szállást Attila gépe méri, otthoni
kapcsolatról, ahol az oldal szűrő nélkül, rendesen kiszolgál (pc_meres.py). Ha mégis üres vagy
ellenőrző oldal jön, rövid várakozás után még kétszer próbálkozunk, aztán hibát jelzünk.
"""
import datetime as dt
import re
import time

from .kozos import FOGLALT, RESZBEN, SZABAD, Munkamenet, honapok

ALAP = "https://nethotelbooking.net"
SID = re.compile(r"location\.hash\s*=\s*'([A-Z0-9]{20,})'")
HID = re.compile(r"images\.resnweb\.net/(\d+)/")


def mer(slug, kezdo, napok, egysegek=1):
    url = f"{ALAP}/hotels/{slug}/"
    for kiserlet in range(3):
        if kiserlet:
            time.sleep(20 * kiserlet)
        s = Munkamenet()
        try:
            oldal = s.get(url)
        except Exception:
            oldal = ""
        sid, hid = SID.search(oldal), HID.search(oldal)
        if sid and hid:
            break
    else:
        raise RuntimeError(f"nem jött meg a szállás oldala ({len(oldal)} bájt); a foglalómotor "
                           f"robotszűrője nem engedte át – ezt a szállást a gépről mérjük (pc_meres.py)")
    sid, hid = sid.group(1), hid.group(1)
    nyers = {}
    for y, m in honapok(kezdo, napok):
        adat = {"sid": sid, "method[name]": "get_events", "method[params][hotelID]": hid,
                "method[params][lang]": "hu", "method[params][year]": str(y),
                "method[params][month]": f"{m:02d}"}
        j = s.post_json(f"{ALAP}/ajax/booking/index", adat, referer=url)
        blokk = j.get("0") or {}
        for e in blokk.get("closed") or []:
            try:
                nap = dt.date(y, m, int(e["date"]))
            except (ValueError, KeyError):
                continue
            nyers[nap] = "+".join(e.get("restrictions") or []) or "jelolt"
    eredmeny = []
    for i in range(napok):
        nap = kezdo + dt.timedelta(days=i)
        r = nyers.get(nap)
        if r is None:
            allapot = SZABAD
        elif "closed" in r.split("+"):
            allapot = FOGLALT
        else:
            allapot = RESZBEN if egysegek > 1 else SZABAD
        eredmeny.append((nap, allapot, r or ""))
    return eredmeny
