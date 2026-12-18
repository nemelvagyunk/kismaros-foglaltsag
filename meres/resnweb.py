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

2026-12-14 óta a szűrő sebességkorlátot is alkalmaz: ha rövid idő alatt sok szállást kérdezünk le
egymás után, a sor végén lévők HTTP 403-at kapnak (pár órával később ugyanaz a lekérés átmegy).
Ezért udvariasan széthúzzuk a lekéréseket: egy szálláson belül legalább KERES_TEMPO_MP másodperc
telik el két kérés között, két szállás között pedig legalább SZALLAS_SZUNET_MP másodperc.
(Egy szállás = 1 oldal + havonta 1 naptárkérés, 60 napra 3–4 kérés.) Ami így is 403-at kap, azt
a futtat.py --ujraprobal kapcsolója pár perc múlva még egyszer megpróbálja.
2026-12-17 óta a szűrő a sorozat közben 403 helyett üres (nem JSON) választ is ad a naptárkérésre;
ezt is „később újrapróbálandó” hibának jelezzük, és amit a hajnali mérés így sem kap meg, azt a
gép 06:30-as és 10:00-s pótló köre (pc_meres.py --potlo) méri le.
12-17 és 12-18 között 75 mp-es szünettel is mindig csak az első szállás ment át, a többi (5 perc
múlva is) üres választ kapott; másfél óra szünet után ismét rendben volt. A szűrő tehát egy
IP-címről csak néhány (böngészőtoken nélküli) kérést enged pár perc alatt – egy szállás 4 kérés.
Ezt betartjuk: két szállás között 6 perc szünet, így 5 percen belül sosem megy több kérés, mint
egy szállásé. (A 8 szállás így kb. 45 perc.) A szűrőt nem játsszuk ki (nem utánzunk böngészőt).
"""
import datetime as dt
import re
import time

from .kozos import FOGLALT, RESZBEN, SZABAD, Munkamenet, honapok

ALAP = "https://nethotelbooking.net"
SID = re.compile(r"location\.hash\s*=\s*'([A-Z0-9]{20,})'")
HID = re.compile(r"images\.resnweb\.net/(\d+)/")

KERES_TEMPO_MP = 5.0       # két kérés között ugyanazon a szálláson belül
SZALLAS_SZUNET_MP = 360.0  # két szállás lekérése között (6 perc, lásd fent)
_utolso_vege = 0.0


def _szunet():
    varni = _utolso_vege + SZALLAS_SZUNET_MP - time.time()
    if varni > 0:
        time.sleep(varni)


def mer(slug, kezdo, napok, egysegek=1):
    global _utolso_vege
    _szunet()
    try:
        return _mer(slug, kezdo, napok, egysegek)
    finally:
        _utolso_vege = time.time()


def _mer(slug, kezdo, napok, egysegek):
    url = f"{ALAP}/hotels/{slug}/"
    for kiserlet in range(3):
        if kiserlet:
            time.sleep(20 * kiserlet)
        s = Munkamenet()
        s.TEMPO_MP = KERES_TEMPO_MP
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
        try:
            j = s.post_json(f"{ALAP}/ajax/booking/index", adat, referer=url)
        except ValueError:
            # 2026-12-17 óta a szűrő a sorozat közben nem 403-at, hanem üres / ellenőrző választ ad
            raise RuntimeError("a naptár nem adott adatot (a robotszűrő ellenőrző válasza) – "
                               "később újrapróbáljuk") from None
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
