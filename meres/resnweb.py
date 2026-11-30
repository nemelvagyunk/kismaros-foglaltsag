"""RESnWEB (nethotelbooking.net) naptár.

A szálláshely oldala (nethotelbooking.net/hotels/<slug>/) munkamenet-azonosítót (sid) és
szállodaazonosítót ad; a naptár havonta a /ajax/booking/index végpontról, a get_events
metódussal tölti a napokat. A "closed" listában lévő nap = az az éj nem foglalható.
Több egységes helynél (pl. Maroska) a naptár a hely egészére szól: "closed" = minden egység
foglalt; ha a nap szerepel a listán, de korlátozás nélkül, akkor van foglalt egység, de nem mind.

2026. 11. 26. este óta a nethotelbooking.net egy AWS WAF ellenőrzést (challenge) tett az oldal
elé: a sima HTTP-kérés HTTP 202-t és üres oldalt kap (x-amzn-waf-action: challenge). Ilyenkor
egy valódi Chromium böngészővel (Playwright) töltjük be a szállás oldalát, és a naptárat a
böngészőből kérjük le, ugyanúgy, ahogy az oldal maga teszi. Egy böngésző szolgál ki minden
RESnWEB-szállást, futásonként szállásonként egy oldalbetöltés + havonta egy naptárkérés.
"""
import atexit
import datetime as dt
import json
import re
import time

from .kozos import FOGLALT, RESZBEN, SZABAD, Munkamenet, honapok

ALAP = "https://nethotelbooking.net"
SID = re.compile(r"location\.hash\s*=\s*'([A-Z0-9]{20,})'")
HID = re.compile(r"images\.resnweb\.net/(\d+)/")


def _azonositok(oldal):
    sid, hid = SID.search(oldal or ""), HID.search(oldal or "")
    return (sid.group(1), hid.group(1)) if sid and hid else (None, None)


class _Bongeszo:
    """Egyetlen, futás végéig nyitva tartott Chromium (Playwright)."""

    def __init__(self):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as e:
            raise RuntimeError("a RESnWEB oldal ellenőrzést kér (AWS WAF), ehhez böngésző kell, "
                               "de a playwright nincs telepítve") from e
        self.pw = sync_playwright().start()
        self.bongeszo = self.pw.chromium.launch()
        self.lap = self.bongeszo.new_context(locale="hu-HU").new_page()
        atexit.register(self.zar)

    def zar(self):
        try:
            self.bongeszo.close()
            self.pw.stop()
        except Exception:
            pass

    def oldal(self, url, varakozas=60):
        """Betölti az oldalt; az ellenőrző oldal magától lefut és újratölt, megvárjuk a valódit."""
        self.lap.goto(url, wait_until="domcontentloaded", timeout=varakozas * 1000)
        html, hatarido = "", time.time() + varakozas
        while time.time() < hatarido:
            try:
                html = self.lap.content()
            except Exception:  # épp navigál (az ellenőrzés utáni újratöltés)
                html = ""
            if all(_azonositok(html)):
                break
            self.lap.wait_for_timeout(1000)
        return html

    def post_json(self, url, adat):
        v = self.lap.evaluate(
            """async ([url, adat]) => {
                const r = await fetch(url, {method: "POST", credentials: "same-origin",
                    headers: {"Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                              "X-Requested-With": "XMLHttpRequest"},
                    body: new URLSearchParams(adat).toString()});
                return {statusz: r.status, waf: r.headers.get("x-amzn-waf-action"), szoveg: await r.text()};
            }""", [url, adat])
        if v["statusz"] != 200 or v["waf"]:
            raise RuntimeError(f"a naptárkérés nem sikerült a böngészőből (HTTP {v['statusz']}, "
                               f"WAF: {v['waf'] or '-'}, {len(v['szoveg'])} bájt)")
        return json.loads(v["szoveg"])


_bongeszo = None


def _bongeszo_peldany():
    global _bongeszo
    if _bongeszo is None:
        _bongeszo = _Bongeszo()
    return _bongeszo


def mer(slug, kezdo, napok, egysegek=1):
    url = f"{ALAP}/hotels/{slug}/"
    s = Munkamenet()
    try:
        oldal = s.get(url)
    except Exception:
        oldal = ""
    sid, hid = _azonositok(oldal)
    if sid:
        def lekeres(adat):
            return s.post_json(f"{ALAP}/ajax/booking/index", adat, referer=url)
    else:
        # sima kérésre üres ellenőrző oldal jön (AWS WAF) – böngészővel töltjük be
        b = _bongeszo_peldany()
        oldal = b.oldal(url)
        sid, hid = _azonositok(oldal)
        if not sid:
            raise RuntimeError(f"a böngészőben sem töltődött be a szállás oldala "
                               f"({len(oldal)} bájt; az AWS WAF ellenőrzés nem engedte át?)")

        def lekeres(adat):
            return b.post_json(f"{ALAP}/ajax/booking/index", adat)

    nyers = {}
    for y, m in honapok(kezdo, napok):
        adat = {"sid": sid, "method[name]": "get_events", "method[params][hotelID]": hid,
                "method[params][lang]": "hu", "method[params][year]": str(y),
                "method[params][month]": f"{m:02d}"}
        j = lekeres(adat)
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
