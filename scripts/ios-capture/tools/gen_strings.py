"""Generate the per-locale strings files the Maestro flows read (read-only on the catalogs).

Reads the app's i18n catalogs {en,es,fr,de}.ts from the directory named by the CATALOG_DIR environment variable (a checkout of the
app at the commit of the build under test) and writes, under the output folder:
  strings/<lang>.json   {"S_NAME": "<regex>"}, one file per language
  STRINGS.md            the raw catalog text per locale, for review
  strings/SOURCE.txt    the sha256 of each catalog file the strings were made from
fr-CA is NOT generated: the Canadian French listing ships from the fr captures (audit F5).

F1 (audit): on iOS a Pressable that carries an accessibilityLabel is found by THAT label, not by its visible text (pilot lesson),
so every name that stands for a control is built from the app's a11y key where one exists. A visible-text key is used only for
text that is read, never tapped.

Every value is a REGEX for a Maestro text selector (matched against the whole accessibility label or text, case-insensitive):
literal parts are escaped, placeholders are replaced from CONTEXT (or by '.+'), every kind of space becomes a class that also
matches NBSP and the narrow no-break space of French, both apostrophes match, and '...' matches the ellipsis character.

Usage: CATALOG_DIR=<app>/src/i18n/catalogs python -I gen_strings.py <out_dir>
       python -I gen_strings.py <out_dir> --check   (exit 1 when the committed files differ from a fresh generation)
Exit code 1 when a key is missing in en (a catalog drift the CI check must stop on).
"""
import hashlib
import io
import json
import os
import re
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
CAT_DIR = os.environ.get("CATALOG_DIR", "")
LANGS = ["en", "es", "fr", "de"]

# name -> (catalog key, mode[, context])
# mode: exact | contains | prefix (text up to the first placeholder or ellipsis, then .*) | tmpl (placeholders filled) | exact_n
KEYS = {
    # first run and setup. The disclosure dialog merges title and body into ONE label on iOS, so the anchor is its button (pilot).
    "S_NOT_NOW": ("common.notNow", "exact"),
    # 1.6.1 first-run tour sheet: its Skip button is found by the a11y label (TourSheet.tsx: a11y={t('tour.skipA11y')})
    "S_TOUR_SKIP": ("tour.skipA11y", "exact"),
    # a11y key, not the visible 'Select City in Settings' (SearchScreen.tsx: accessibilityLabel={t('search.noLocation.a11y')})
    "S_NOLOC_ACTION": ("search.noLocation.a11y", "exact"),
    # the radio's label carries its state, so a whole-string exact match is not safe
    "S_MANUAL": ("settings.location.manual", "contains"),
    "S_CITY_PH": ("settings.location.searchPlaceholderShort", "prefix"),
    "S_SELECT_CITY": ("settings.location.selectA11y", "tmpl"),
    "S_SELECTED_CITY": ("settings.location.selectedCity", "prefix"),
    "S_UPDATE_REQUIRED": ("updates.required.title", "exact"),
    "S_CLOSE": ("common.close", "exact"),
    # back controls are custom: the label is 'Back to {destination}' or 'Go back' (BackButton.tsx), never the visible 'Back'
    "S_GO_BACK": ("nav.goBack", "exact"),
    "S_BACK_TO": ("nav.backTo", "tmpl"),
    # navigation (iPhone top bar, iPad rail)
    "S_OPEN_SETTINGS": ("search.openSettings", "exact"),
    "S_VIEW_FAVS": ("search.viewFavourites", "exact"),
    "S_RAIL_SETTINGS": ("nav.rail.settings", "exact"),
    "S_RAIL_FAVS": ("nav.rail.favourites", "exact_n"),
    "S_RAIL_SEARCH": ("nav.rail.search", "exact"),
    # search, favourites
    "S_SEARCH_PH": ("search.box.placeholder", "prefix"),
    "S_SEARCH_BOX": ("search.box.a11y", "exact"),
    "S_FAV_ADD_LAKEVIEW": ("favourite.add.a11y", "tmpl", {"artist": "Lakeview"}),
    "S_FAV_ADD_SCOFIELD": ("favourite.add.a11y", "tmpl", {"artist": "John Scofield"}),
    "S_FAV_ADD_TWRP": ("favourite.add.a11y", "tmpl", {"artist": "TWRP"}),
    "S_OPEN_PROFILE": ("search.row.open", "prefix"),
    "S_PLAN_LOADING": ("plan.loading", "prefix"),
    "S_SEARCHING": ("search.status.searching", "prefix"),
    "S_SEARCHING_STILL": ("search.status.still", "prefix"),
    "S_SEARCH_CLEAR": ("search.box.clearA11y", "exact"),
    "S_RECENT_CLEAR": ("search.recent.clearA11y", "exact"),
    "S_RECENT_CLEAR_CONFIRM": ("search.recent.clear", "exact"),
    "S_PUSH_DECLINE": ("push.sheet.decline", "exact"),
    "S_FAV_STATUS_3": ("favourites.status.dates.other", "tmpl"),
    # F10: the Home strip that must not be in c7 / c8 (shown in capitals by the component; the match is case-insensitive)
    "S_NEW_FROM_FOLLOWED": ("newFromFollowed.header", "contains"),
    # show chain
    "S_LINEUP": ("event.lineupHeader", "exact"),
    "S_PLAN_TRIP": ("trip.plan.a11y", "exact"),
    "S_WHOLE_TRIP": ("trip.sheet.wholeTrip", "prefix"),
    "S_WE_DO_NOT_SELL": ("trip.sheet.weDoNotSell", "contains"),
    "S_TOTAL_EST": ("trip.card.totalEstimate", "prefix"),
    "S_CALCULATING": ("trip.card.calculating", "prefix"),
    "S_NO_FARE": ("trip.reason.noFareNearShow", "exact"),
    "S_NOT_PRICED": ("trip.reason.noPriceAvailable", "exact"),
    "S_PRICE_TBA": ("price.tba", "exact"),
    "S_SAVE": ("myShows.save", "exact"),
    "S_SAVED": ("myShows.saved", "contains"),
    "S_REM_NO": ("remindersOffer.no", "exact"),
    "S_CHECKLIST": ("myShows.checklist.title", "contains"),
    # plan
    "S_DATES": ("plan.datesChip", "prefix"),
    "S_PLAN_SHEET_TITLE": ("plan.sheet.title", "exact"),
    "S_PLAN_CITY_LABEL": ("plan.sheet.city", "exact"),
    "S_PLAN_SHOW": ("plan.sheet.show", "exact"),
    "S_NEXT_MONTH": ("calendar.nextMonth", "exact"),
    "S_PLAN_HEADER": ("plan.header", "tmpl"),
    # settings guard (F1, F5): the a11y label of the My currency option, with USD filled in. It matches only when the app's
    # detected currency IS USD, so the assert is positive: a CAD or EUR phone region cannot pass it.
    "S_PRICES_MY_CURRENCY_USD": ("settings.prices.myCurrencyA11y", "tmpl", {"currency": "USD"}),
    # English leftovers that must NOT appear in es / fr (fee line and its server-sent English source)
    "S_FEE_EN": ("ticketNote.eventimUs", "tmpl"),
    "S_FEE_EN_SHORT": ("ticketNote.eventimUs.short", "tmpl"),
}
EN_LEFTOVER = {"S_FEE_EN", "S_FEE_EN_SHORT"}  # always generated from the EN text, in every locale

CONTEXT = {
    "city": "New York",
    "where": "New York",
    "count": "3",
    "withDates": "3",
    "currency": "USD",
    "amount": ".+",
    "range": ".+",
    "destination": ".+",
    "artist": ".+",
}


def read_catalog(name):
    return open(CAT_DIR + name + ".ts", encoding="utf-8").read()


def load(src):
    out = {}
    for m in re.finditer(
        r"""^\s*['"]([A-Za-z0-9_.]+)['"]\s*:\s*\{\s*(?:\n\s*)?text:\s*(?:'((?:[^'\\]|\\.)*)'|"((?:[^"\\]|\\.)*)")""",
        src,
        re.M,
    ):
        out[m.group(1)] = m.group(2) if m.group(2) is not None else m.group(3)
    for m in re.finditer(r"""^\s*['"]([A-Za-z0-9_.]+)['"]\s*:\s*"((?:[^"\\]|\\.)*)"\s*,""", src, re.M):
        out.setdefault(m.group(1), m.group(2))
    return {k: v.replace("\\'", "'").replace('\\"', '"') for k, v in out.items()}


def lookup(cats, lang, key):
    chain = {"en": ["en"], "es": ["es", "en"], "fr": ["fr", "en"], "de": ["de", "en"]}[lang]
    for c in chain:
        if key in cats[c]:
            return cats[c][key]
    return None


def esc_literal(s):
    out = []
    i = 0
    while i < len(s):
        ch = s[i]
        if s.startswith("...", i):
            out.append("(?:\\.\\.\\.|\\u2026)")
            i += 3
            continue
        if ch == "…":
            out.append("(?:\\.\\.\\.|\\u2026)")
        elif ch in "   ":
            out.append("[\\s\\u00A0\\u202F]")
        elif ch in "'’":
            out.append("['\\u2019]")
        elif ch in "\\.^$|?*+()[]{}":
            out.append("\\" + ch)
        elif ord(ch) > 126:
            out.append("\\u%04X" % ord(ch))
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def to_regex(text, mode, ctx=None):
    if mode == "exact":
        return esc_literal(text)
    if mode == "contains":
        return ".*" + esc_literal(text) + ".*"
    if mode == "exact_n":
        # a rail item that may carry a count after a comma ("Favourites, 3")
        return esc_literal(text) + "(?:,[\\s\\u00A0\\u202F]*[0-9]+)?"
    if mode == "prefix":
        cut = re.split(r"\{|\.\.\.|…", text)[0].rstrip()
        return esc_literal(cut) + ".*"
    parts = re.split(r"(\{[A-Za-z]+\})", text)
    out = []
    for p in parts:
        m = re.fullmatch(r"\{([A-Za-z]+)\}", p)
        if m:
            val = (ctx or {}).get(m.group(1), CONTEXT.get(m.group(1), ".+"))
            out.append(esc_literal(val) if val != ".+" else ".+")
        else:
            out.append(esc_literal(p))
    return "".join(out)


def render(sources):
    """-> {relative path: text} for every generated file."""
    cats = {n: load(s) for n, s in sources.items()}
    files = {}
    bad = 0
    for lang in LANGS:
        vals = {}
        for name, spec in KEYS.items():
            key, mode = spec[0], spec[1]
            ctx = spec[2] if len(spec) > 2 else None
            src_lang = "en" if name in EN_LEFTOVER else lang
            raw = lookup(cats, src_lang, key)
            if raw is None:
                print("MISSING key %s for %s" % (key, src_lang))
                if lang == "en":
                    bad += 1
                continue
            vals[name] = to_regex(raw, mode, ctx)
        files["strings/%s.json" % lang] = json.dumps(vals, indent=1, sort_keys=True, ensure_ascii=True) + "\n"
        print("%s: %d names" % (lang, len(vals)))
    md = ["# Strings the flows read (generated by tools/gen_strings.py; raw catalog text per locale)", "",
          "| Name | catalog key | en | es | fr | de |", "|---|---|---|---|---|---|"]
    for name, spec in KEYS.items():
        row = [name, spec[0]]
        for lang in LANGS:
            raw = lookup(cats, lang, spec[0])
            row.append("(falls back to en)" if raw is None else raw.replace("|", "/").replace("\n", " "))
        md.append("| " + " | ".join(row) + " |")
    files["STRINGS.md"] = "\n".join(md) + "\n"
    src_lines = ["%s.ts sha256 %s" % (n, hashlib.sha256(sources[n].encode("utf-8")).hexdigest()) for n in LANGS]
    files["strings/SOURCE.txt"] = "\n".join(src_lines) + "\n"
    return files, bad


def main(out_dir, check):
    sources = {n: read_catalog(n) for n in LANGS}
    files, bad = render(sources)
    if check:
        diff = 0
        for rel, text in files.items():
            path = os.path.join(out_dir, rel)
            have = open(path, encoding="utf-8", newline="").read() if os.path.isfile(path) else None
            if have != text:
                print("DIFFERS: %s" % rel)
                diff += 1
        print("check: %d files compared, %d differ" % (len(files), diff))
        return 1 if (diff or bad) else 0
    os.makedirs(os.path.join(out_dir, "strings"), exist_ok=True)
    for rel, text in files.items():
        with open(os.path.join(out_dir, rel), "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    return 1 if bad else 0


if __name__ == "__main__":
    if not CAT_DIR:
        sys.exit("CATALOG_DIR is required: the app's src/i18n/catalogs folder at the commit of the build under test")
    if not CAT_DIR.endswith(("/", "\\")):
        CAT_DIR += "/"
    args = [a for a in sys.argv[1:] if a != "--check"]
    sys.exit(main(args[0] if args else ".", "--check" in sys.argv[1:]))
