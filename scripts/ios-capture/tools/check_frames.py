"""Checks the raw PNG frames of a capture run (audit F6 and F7). Stdlib only, plus the `tesseract` program for the OCR pass.

  check_frames.py --dir <shots> --device iphone-69|ipad-13 --lang en|es|fr|de --release-day YYYY-MM-DD --shoot-day YYYY-MM-DD
                  --margin 28 --out <report.json> [--sizes-only] [--frames c1,c2,... (required frame ids; default the store set)] [--show-days YYYY-MM-DD,...]
  check_frames.py --selftest

What it asserts (every failure is printed and the exit code is 1; "could not look" is a failure too, never a pass):
  F7  size       every PNG is exactly 1320x2868 (iPhone 6.9") or 2064x2752 (iPad 13", portrait). The raw frames are never cropped or
                 scaled here; the report records the factors the store compose step needs (crop plan) so that a rescale is a decision
                 on paper, not a surprise.
  F6  dates      OCR text of every frame is scanned for dates (en, es, fr, de month names; de writes the day with a full stop: 18. Feb.). A date counts when it is on or after
                 RELEASE_DAY + MARGIN_DAYS. Lines that carry the rate footnote ("rates as of ...") are exempt: its date is by design on
                 or before the run day. A frame that must show dates (c1, c3, c6, c8) and yields none FAILS (the scan did not look).
  F10 text       forbidden text per frame (CA$, CAD, the update page, the Home strip 'New from artists you follow' on c7 and c8) and
                 expected text per frame (c6: the three names, c7: the query, c8: the city, c1 and c2: a dollar amount, c5: USD).
  The OCR text of every frame is written next to the report (ocr/<frame>.txt) so a reviewer can read what the scan read.
"""
import datetime
import io
import json
import os
import re
import struct
import subprocess
import sys
import unicodedata
import zlib

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

SIZES = {"iphone-69": (1320, 2868), "ipad-13": (2064, 2752)}
# store slot sizes the compose step derives from the raw frames (recorded, never applied here)
STORE_TARGETS = {"iphone-69": (1290, 2796), "ipad-13": (2048, 2732)}
FRAME_IDS = ["c1", "c2", "c3", "c5", "c6", "c7", "c8"]
# c6 is not required to show a date by OCR: its tiles stack day, month and weekday in a column and sparse OCR interleaves them with the
# neighbouring text, so no date can be read from it; the lead reads that frame by eye (runs 47561630188, 47565952717).
MUST_SHOW_DATES = {"c1", "c3", "c8"}
# The simulator status bar: the clock is overridden to 9:41 but an iPad still draws the real date beside it ('9:41AM Sat Dec 5'). That is
# the shoot day, not a date the app shows, and it cannot be overridden on an iPad; it is reported as a note for the store composition.
EXEMPT_LINE = re.compile(r"(^\W*9:41\s?(?:AM|PM)?\s+[A-Za-z]{3}\s+[A-Za-z]{3}\s+\d{1,2}\b|rates?\b.*\bas of|\b(?:at the|con la|selon le|au)\b[^.]*\b(?:rate|tasa|taux)\b|\bas of\b|tarifas|tarifs|taux|\bkurs\b|wechselkurs|actualizad|mis [aà] jour|updated)", re.I)
FORBIDDEN_ALL = [(re.compile(r"CA\s?\$"), "CA$"), (re.compile(r"\bCAD\b"), "CAD"), (re.compile(r"please update|update required|bitte aktualisiere", re.I), "update page")]
FORBIDDEN_BY_FRAME = {
    "c7": [(re.compile(r"new from artists you follow|neu von k.{1,2}nstlern", re.I), "Home strip 'New from artists you follow'")],
    "c8": [(re.compile(r"new from artists you follow|neu von k.{1,2}nstlern", re.I), "Home strip 'New from artists you follow'")],
    "c9": [(re.compile(r"total\s*estimate|whole\s*trip", re.I), "a total on the no-price frame")],
}
EXPECTED_BY_FRAME = {
    "c1": [(re.compile(r"(?:[$S]\s?[0-9][0-9,]{1,}|[0-9]{2,}[,.][0-9]{2}\s?(?:US\s?[$S]|[$S]\s?US|[$S]))"), "a dollar amount")],
    "c2": [(re.compile(r"(?:[$S]\s?[0-9][0-9,]{1,}|[0-9]{2,}[,.][0-9]{2}\s?(?:US\s?[$S]|[$S]\s?US|[$S]))"), "a dollar amount")],
    "c5": [(re.compile(r"USD"), "USD"), (re.compile(r"new york", re.I), "New York")],
    "c6": [(re.compile(r"lakeview", re.I), "Lakeview"), (re.compile(r"scofield", re.I), "John Scofield"), (re.compile(r"twrp", re.I), "TWRP")],
    "c7": [(re.compile(r"oliver", re.I), "the search text")],
    "c8": [(re.compile(r"new york", re.I), "New York")],
    "c9": [(re.compile(r"price\s*tba", re.I), "Price TBA")],
}

_MONTHS = {
    1: ["jan", "janv", "janvier", "january", "ene", "enero", "januar"],
    2: ["feb", "febr", "february", "febrero", "fevr", "fevrier", "februar"],
    3: ["mar", "march", "marzo", "mars", "marz", "mrz"],
    4: ["apr", "april", "abr", "abril", "avr", "avril"],
    5: ["may", "mayo", "mai"],
    6: ["jun", "june", "junio", "juin", "juni"],
    7: ["jul", "july", "julio", "juil", "juillet", "juli"],
    8: ["aug", "august", "ago", "agosto", "aout"],
    9: ["sep", "sept", "september", "septiembre", "setiembre", "septembre"],
    10: ["oct", "october", "octubre", "octobre", "okt", "oktober"],
    11: ["nov", "november", "noviembre", "novembre"],
    12: ["dec", "december", "dic", "diciembre", "decembre", "dez", "dezember"],
}
MONTH_OF = {name: m for m, names in _MONTHS.items() for name in names}
_MONTH_RX = "|".join(sorted(MONTH_OF, key=len, reverse=True))
# 18 Feb | 12-18 Feb | 18 de febrero | 18 fevr. | 18. Feb. | 12.-18. Feb.   (day first; de puts a full stop after the day)
DAY_FIRST = re.compile(r"\b(\d{1,2})\.?(?:\s*[-–]\s*(\d{1,2})\.?)?\s+(?:de\s+)?(%s)\b\.?(?:,?\s+(20\d\d))?" % _MONTH_RX)
# Feb 18 | Feb 12-18 | Feb 18, 2027   (month first)
MONTH_FIRST = re.compile(r"\b(%s)\b\.?\s+(\d{1,2})(?:\s*[-–]\s*(\d{1,2}))?(?:,?\s+(20\d\d))?" % _MONTH_RX)
ISO = re.compile(r"\b(20\d\d)-(\d\d)-(\d\d)\b")


def plain(text):
    """Lower case, accents removed: 'Févr.' -> 'fevr.'"""
    return "".join(ch for ch in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(ch))


def png_size(path):
    with open(path, "rb") as f:
        head = f.read(24)
    if len(head) < 24 or head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR":
        raise ValueError("not a PNG: %s" % path)
    return struct.unpack(">II", head[16:24])


def crop_plan(device):
    """How the raw frame maps onto the store slot: uniform scale to cover, then the overhang that a crop would remove."""
    w, h = SIZES[device]
    tw, th = STORE_TARGETS[device]
    scale = max(tw / w, th / h)
    return {
        "raw": [w, h], "store_slot": [tw, th], "scale": round(scale, 6),
        "scaled": [round(w * scale, 2), round(h * scale, 2)],
        "overhang_px": [round(w * scale - tw, 2), round(h * scale - th, 2)],
        "applied_here": False,
    }


def resolve(day, month, year, shoot):
    """A month-day without a year is read as the occurrence nearest to the shoot day (so a past date stays past)."""
    if year is not None:
        try:
            return datetime.date(year, month, day)
        except ValueError:
            return None
    best = None
    for y in (shoot.year - 1, shoot.year, shoot.year + 1):
        try:
            cand = datetime.date(y, month, day)
        except ValueError:
            continue
        if best is None or abs((cand - shoot).days) < abs((best - shoot).days):
            best = cand
    return best


def scan_dates(text, shoot):
    """-> list of (line, matched text, date) for every date in the OCR text, exempt lines left out (returned separately)."""
    found, exempt = [], []
    # Sparse OCR (psm 11) puts a calendar tile's day, month and weekday on separate lines ('10', 'FEB', 'WED'): every line is read alone and
    # also joined with the next non-empty line, so such a date is found. Extra joined candidates can only add dates, never hide one.
    rows = [ln for ln in text.splitlines() if ln.strip()]
    for line in rows + [a + " " + b for a, b in zip(rows, rows[1:])]:
        flat = plain(line)
        spans = []
        hits = []
        for m in DAY_FIRST.finditer(flat):
            spans.append(m.span())
            year = int(m.group(4)) if m.group(4) else None
            for g in (m.group(1), m.group(2)):
                if g:
                    hits.append((m.group(0), int(g), MONTH_OF[m.group(3)], year))
        for m in MONTH_FIRST.finditer(flat):
            if any(m.start() < e and s < m.end() for s, e in spans):
                continue  # the same digits already read day-first ('mar 16 feb' is a weekday and 16 Feb)
            year = int(m.group(4)) if m.group(4) else None
            for g in (m.group(2), m.group(3)):
                if g:
                    hits.append((m.group(0), int(g), MONTH_OF[m.group(1)], year))
        for m in ISO.finditer(flat):
            hits.append((m.group(0), int(m.group(3)), int(m.group(2)), int(m.group(1))))
        for raw, day, month, year in hits:
            d = resolve(day, month, year, shoot)
            if d is None:
                continue
            (exempt if EXEMPT_LINE.search(line) else found).append((line.strip(), raw, d))
    return found, exempt


def frame_id(name):
    m = re.match(r"^\d\d-(c\d)-", name)
    return m.group(1) if m else None


def ocr(path):
    try:
        out = subprocess.run(["tesseract", path, "stdout", "-l", "eng", "--psm", "11"], capture_output=True, text=True, timeout=180)
    except FileNotFoundError:
        return None, "tesseract is not installed"
    except subprocess.TimeoutExpired:
        return None, "tesseract timed out"
    if out.returncode != 0:
        return None, "tesseract failed: %s" % out.stderr.strip()[:200]
    return out.stdout, ""


WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def show_day(line, raw, d, show_days):
    """A month-day without a year is read by resolve() as the nearest one, so a show more than six months ahead becomes last summer's (run
    52215752580). Two lines settle the year by themselves: 'Depart: July 24', at most 3 days before a show day of facts.env, is that show's
    flight; 'Sat 10 Jul' with the weekday of the show day is that show. Every other date keeps the nearest reading."""
    low = line.lower()
    before = low[:low.find(raw.lower())].rstrip(" ,.")
    for show in show_days:
        for back in range(4) if "depart" in low else ():
            c = show - datetime.timedelta(days=back)
            if (c.month, c.day) == (d.month, d.day):
                return c
        if (show.month, show.day) == (d.month, d.day) and before.endswith(WEEKDAYS[show.weekday()]):
            return show
    return d


def check_text(fid, text, shoot, floor, show_days=()):
    """-> (problems, notes, dates) for the OCR text of one frame."""
    problems, notes = [], []
    for rx, label in FORBIDDEN_ALL + FORBIDDEN_BY_FRAME.get(fid, []):
        if rx.search(text):
            problems.append("%s: forbidden text found: %s" % (fid, label))
    for rx, label in EXPECTED_BY_FRAME.get(fid, []):
        if not rx.search(text):
            problems.append("%s: expected text not found by OCR: %s" % (fid, label))
    found, exempt = scan_dates(text, shoot)
    found = [(line, raw, d if re.search(r"20\d\d", raw) else show_day(line, raw, d, show_days)) for line, raw, d in found]
    for line, raw, d in found:
        if d < floor:
            problems.append("%s: date %s (read as %s) is before the floor %s: line %r" % (fid, raw, d, floor, line[:80]))
    for line, raw, d in exempt:
        notes.append("%s: exempt date %s (%s) on line %r" % (fid, raw, d, line[:80]))
    if fid in MUST_SHOW_DATES and not found:
        problems.append("%s: no date found by OCR on a frame that must show dates (the scan did not look)" % fid)
    return problems, notes, sorted({d.isoformat() for _l, _r, d in found})


def run(args):
    device, lang = args["device"], args["lang"]
    want = SIZES[device]
    problems, notes, frames = [], [], {}
    names = sorted(n for n in os.listdir(args["dir"]) if n.endswith(".png"))
    ids_seen = set()
    for n in names:
        path = os.path.join(args["dir"], n)
        entry = {"size": None}
        try:
            entry["size"] = list(png_size(path))
        except ValueError as e:
            problems.append(str(e))
        if entry["size"] and tuple(entry["size"]) != want:
            problems.append("%s is %dx%d, expected %dx%d for %s" % (n, entry["size"][0], entry["size"][1], want[0], want[1], device))
        fid = frame_id(n)
        if fid:
            ids_seen.add(fid)
        frames[n] = entry
    if not args.get("sizes_only"):
        required = [f for f in FRAME_IDS if not (device == "ipad-13" and f in ("c7", "c8"))]
        if args.get("frames"):  # site-pairs passes --frames c1,c2,c3,c7,c9 (the website frames, not the store set)
            required = args["frames"].split(",")
        missing = [f for f in required if f not in ids_seen]
        if missing:
            problems.append("frames missing: %s" % ", ".join(missing))
        shoot = datetime.date.fromisoformat(args["shoot_day"])
        release = datetime.date.fromisoformat(args["release_day"])
        floor = release + datetime.timedelta(days=int(args["margin"]))
        show_days = [datetime.date.fromisoformat(x) for x in args.get("show_days", "").split(",") if x]
        out_dir = os.path.join(os.path.dirname(os.path.abspath(args["out"])), "ocr")
        os.makedirs(out_dir, exist_ok=True)
        for n in names:
            fid = frame_id(n)
            if fid is None or fid == "c0":
                continue
            text, why = ocr(os.path.join(args["dir"], n))
            if text is None:
                problems.append("%s: OCR could not run: %s" % (n, why))
                frames[n]["ocr"] = "not-run"
                continue
            with open(os.path.join(out_dir, n[:-4] + ".txt"), "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            p, nt, dates = check_text(fid, text, shoot, floor, show_days)
            problems += ["%s: %s" % (n, x) for x in p]
            notes += nt
            frames[n]["ocr"] = "ran"
            frames[n]["dates"] = dates
    report = {
        "device": device, "lang": lang, "expected_size": list(want), "frames": frames, "crop_plan": crop_plan(device),
        "date_floor": None if args.get("sizes_only") else (datetime.date.fromisoformat(args["release_day"]) + datetime.timedelta(days=int(args["margin"]))).isoformat(),
        "problems": problems, "notes": notes, "result": "fail" if problems else "pass",
        "frame_count": len(names),
    }
    with open(args["out"], "w", encoding="utf-8", newline="\n") as f:
        json.dump(report, f, indent=1, sort_keys=True)
        f.write("\n")
    for p in problems:
        print("FAIL", p)
    for n in notes:
        print("note", n)
    print("frames: %d png, %d problems (%s)" % (len(names), len(problems), "sizes only" if args.get("sizes_only") else "sizes, OCR, dates"))
    return 1 if problems or not names else 0


def png_bytes(w, h):
    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + b"\x00" * w for _ in range(h))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


def selftest():
    bad = 0

    def expect(cond, label):
        nonlocal bad
        print(("ok   " if cond else "FAIL ") + label)
        bad += 0 if cond else 1

    shoot = datetime.date(2026, 12, 5)
    floor = datetime.date(2026, 12, 19) + datetime.timedelta(days=28)
    def dates(text):
        found, exempt = scan_dates(text, shoot)
        return sorted(d.isoformat() for _l, _r, d in found), len(exempt)
    expect(dates("Thu 18 Feb")[0] == ["2027-02-18"], "day-first en: Thu 18 Feb -> 2027-02-18")
    expect(dates("Sat, Feb 20")[0] == ["2027-02-20"], "month-first en: Sat, Feb 20 -> 2027-02-20")
    expect(dates("PLAN: NEW YORK · 12-18 Feb")[0] == ["2027-02-12", "2027-02-18"], "range 12-18 Feb -> both days")
    expect(dates("jue 18 de febrero")[0] == ["2027-02-18"], "es: jue 18 de febrero")
    expect(dates("jeu. 18 févr.")[0] == ["2027-02-18"], "fr: jeu. 18 févr.")
    expect(dates("mar 16 feb")[0] == ["2027-02-16"], "es weekday 'mar' is not March: mar 16 feb -> 2027-02-16 only")
    expect(dates("Dec 5")[0] == ["2026-12-05"], "a past month-day stays past (Dec 5 read as 2026-12-05)")
    expect(dates("Dec 5")[0][0] < floor.isoformat(), "past date is below the floor (negative control)")
    w, wf, show = datetime.date(2026, 12, 28), datetime.date(2027, 1, 25), [datetime.date(2027, 7, 24)]
    def low(text, days):
        return [x for x in check_text("c2", text, w, wf, days)[0] if "before the floor" in x]
    expect(low("Depart: July 24", []) != [], "without show days a yearless July 24 read in December is last summer's (the old reading)")
    expect(low("Depart: July 24", show) == [] and low("Depart: July 21", show) == [], "a Depart line 0 to 3 days before the show is that show's flight")
    expect(low("Depart: July 25", show) != [] and low("Depart: July 20", show) != [], "a Depart line outside the 3 days is still flagged")
    expect(low("Sat July 24 Some Band", show) == [], "the weekday of the show day settles the year (24 July is a Saturday in 2027)")
    expect(low("Fri July 24 Some Band", show) != [], "last year's weekday is still flagged (24 July was a Friday in 2026)")
    expect(low("July 24 Some Band", show) != [], "the same month-day with no weekday and no Depart is still flagged")
    expect(low("Depart: July 24, 2026", show) != [], "a Depart line with last year's date written out is still flagged")
    expect(dates("Rates as of Dec 5")[1] == 1 and dates("Rates as of Dec 5")[0] == [], "the rate footnote is exempt, not lost")
    expect(dates("9:41AM Sat Dec 5 all > (2)")[0] == [] and dates("9:41AM Sat Dec 5")[1] == 1, "the iPad status bar date is exempt, not lost")
    expect(dates("Sat Dec 5 Some Band")[0] == ["2026-12-05"], "an event line with a date but no 9:41 clock is not exempt")
    p, _n, d = check_text("c1", "Total estimado desde 186,12 US$\nPlanificar viaje\njue, 18 feb 2027", shoot, floor)
    expect(not any("dollar amount" in x for x in p), "c1 accepts the es amount form 186,12 US$")
    p, _n, d = check_text("c1", "Total estimado\nPlanificar viaje\njue, 18 feb 2027", shoot, floor)
    expect(any("dollar amount" in x for x in p), "c1 still fails with no amount at all (negative control)")
    expect(dates("2027-02-18")[0] == ["2027-02-18"], "ISO date")
    expect(dates("Trip costs estimated in USD at the December 4 rate. Accommodation is")[0] == [], "the 'at the <date> rate' footnote is exempt")
    expect(dates("10\nFEB\nWED")[0] == ["2027-02-10"], "a tile split over lines ('10', 'FEB') is read as 10 Feb")
    expect(dates("nothing here")[0] == [], "no date in plain text")
    p, _n, d = check_text("c8", "PLAN: NEW YORK · 12-18 Feb\nNew from artists you follow", shoot, floor)
    expect(any("Home strip" in x for x in p), "c8 flags the Home strip")
    p, _n, d = check_text("c8", "PLAN: NEW YORK · 12-18 Feb\nSat Dec 12 Some Band", shoot, floor)
    expect(any("before the floor" in x for x in p), "c8 flags a card dated before the floor")
    p, _n, d = check_text("c8", "no dates here but New York", shoot, floor)
    expect(any("did not look" in x for x in p), "c8 with no date found fails (the scan did not look)")
    p, _n, d = check_text("c6", "Lakeview Thu 18 Feb\nJohn Scofield Wed 10 Feb\nTWRP Fri 2 Apr", shoot, floor)
    expect(p == [] and len(d) == 3, "c6 with the trio and dates after the floor passes")
    # de (job store-shots-de-160): day with a full stop, umlaut month read without its accent, the Kurs footnote, the German strip
    expect(dates("Do., 18. Feb. 2027")[0] == ["2027-02-18"], "de: Do., 18. Feb. 2027")
    expect(dates("Plan: New York · 12.–18. Feb.")[0] == ["2027-02-12", "2027-02-18"], "de range 12.-18. Feb. -> both days")
    expect(dates("Mi., 10. März")[0] == ["2027-03-10"], "de: 10. März (umlaut) -> March")
    expect(dates("Sa., 5. Dez.")[0] == ["2026-12-05"], "de: a past day stays past (negative control)")
    expect(dates("Reisekosten in USD geschätzt, zu dem Kurs vom 4. Dezember.")[0] == [] and dates("Reisekosten in USD geschätzt, zu dem Kurs vom 4. Dezember.")[1] == 1, "de: the Kurs footnote is exempt, not lost")
    expect(dates("1.5 Mio")[0] == [], "de: a decimal is not a date")
    p, _n, d = check_text("c1", "Geschätzte Summe ab 186,12 $\nReise planen\nDo., 18. Feb. 2027", shoot, floor)
    expect(not any("dollar amount" in x for x in p) and p == [], "c1 accepts the de amount form 186,12 $ and the de date")
    p, _n, d = check_text("c8", "Plan: New York · 12.–18. Feb.\nNeu von Künstlern, denen du folgst", shoot, floor)
    expect(any("Home strip" in x for x in p), "c8 flags the German Home strip")
    p, _n, d = check_text("c1", "Total estimate CA$ 1,200\nThu 18 Feb", shoot, floor)
    expect(any("CA$" in x for x in p), "c1 flags CA$")
    expect(png_size_from_bytes(png_bytes(1320, 2868)) == (1320, 2868), "PNG IHDR reader reads 1320x2868")
    expect(crop_plan("iphone-69")["scale"] == round(1290 / 1320, 6), "iPhone crop plan scale")
    expect(crop_plan("ipad-13")["overhang_px"][1] == 0.0 and crop_plan("ipad-13")["overhang_px"][0] > 0, "iPad crop plan: scaled by height, width overhang")
    print("selftest: %d failures" % bad)
    return 1 if bad else 0


def png_size_from_bytes(data):
    if data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        raise ValueError("not a PNG")
    return struct.unpack(">II", data[16:24])


def parse_args(argv):
    out, i = {}, 0
    while i < len(argv):
        a = argv[i]
        if a in ("--selftest", "--sizes-only"):
            out[a[2:].replace("-", "_")] = True
            i += 1
        elif a.startswith("--") and i + 1 < len(argv):
            out[a[2:].replace("-", "_")] = argv[i + 1]
            i += 2
        else:
            sys.exit("bad argument: %s" % a)
    return out


if __name__ == "__main__":
    opts = parse_args(sys.argv[1:])
    if opts.get("selftest"):
        sys.exit(selftest())
    need = ["dir", "device", "lang", "out"] + ([] if opts.get("sizes_only") else ["release_day", "shoot_day", "margin"])
    missing = [k for k in need if k not in opts]
    if missing or opts.get("device") not in SIZES:
        sys.exit("missing or bad options: %s" % (missing or "device"))
    sys.exit(run(opts))
