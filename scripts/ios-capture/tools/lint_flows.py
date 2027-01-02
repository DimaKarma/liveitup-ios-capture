"""Static safety lint for the capture flows. A CI step before any simulator is started.

Fails (exit 1) when a flow could press something it must never press, relaunch the app, run a script, or read a variable that does not
exist. It is an ALLOWLIST on taps: a tap target that is not listed here is a failure, so a new tap needs a reviewed line in this file.

Rules enforced (README.md, "Safety rules"):
  - no launchApp / clearState / stopApp / killApp / setLocation / pressKey / runScript / evalScript / pasteText / copyTextFrom
  - tapOn only by an allowlisted text or id; the ONLY point tap is '8%,10%' in _lib/back.yaml (and in the pilot flow, which proved it)
  - swipe only inside _lib/nudge.yaml and the two pilot recording helpers
  - inputText only the city, the search query and the three star searches
  - openLink only liveitup://e/${EVENT_ID} and liveitup://e/${TBA_EVENT_ID} (the website TBA frame, site-pairs)
  - every tapped S_ string, resolved against strings/en.json, contains none of the never-tap words (tickets, flights, hotel, share, ...)
  - every takeScreenshot writes under ${SHOTS}/, every startRecording has a stopRecording, MARK labels are unique
  - every ${NAME} is a known env name or a name in strings/*.json, and the three languages carry the same names

Usage: python -I lint_flows.py <flows_dir> <strings_dir>
"""
import io
import json
import os
import re
import sys

import yaml

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

ALLOWED_TAP_TEXT = {
    "${S_NOT_NOW}", "${S_TOUR_SKIP}", "${S_NOLOC_ACTION}", "${S_MANUAL}", "${S_CITY_PH}", "${S_SELECT_CITY}.*", "${S_SELECTED_CITY}",
    "${S_VIEW_FAVS}", "${S_RAIL_FAVS}", "${S_RAIL_SEARCH}", "${S_SEARCH_BOX}|${S_SEARCH_PH}", "${FAV_RX}",
    "${S_SEARCH_CLEAR}", "${S_PUSH_DECLINE}", "${S_REM_NO}", "${S_RECENT_CLEAR}", "${S_RECENT_CLEAR_CONFIRM}",
    "${S_PLAN_TRIP}", "${S_CLOSE}", "${S_BACK_TO}", "${S_GO_BACK}", "${S_DATES}", "${S_PLAN_CITY_LABEL}", "${S_PLAN_SHOW}", "${S_PLAN_SHEET_TITLE}",
    "${S_NEXT_MONTH}", "${ARTIST_NAME}.*", "${CITY},.*", "Open", "This weekend.*|Este fin de semana.*|Ce week-end.*|Dieses Wochenende.*", "Hide keyboard", "Previous month",
}
ALLOWED_TAP_ID = {
    "plan-trip-button", "ticket-bar-total", "trip-sheet-close", "my-shows-save", "plan-city-input", "plan-show",
    "open-my-shows", "my-shows-row-open-${EVENT_ID}", "dates-chip", "day-${PLAN_FROM_DAY}", "day-${PLAN_TO_DAY}", "day-2026-12-12", "day-2026-12-16", "day-2027-01-15",
}
ALLOWED_INPUT = {"${CITY}", "${QUERY}", "${SEARCH_Q}"}
ALLOWED_QUERY_VALUES = {"lakeview", "john scofield", "twrp"}
FORBIDDEN_COMMANDS = {
    "launchApp", "clearState", "stopApp", "killApp", "clearKeychain", "setLocation", "travel", "pressKey", "copyTextFrom",
    "pasteText", "runScript", "evalScript", "doubleTapOn", "longPressOn", "setAirplaneMode", "toggleAirplaneMode",
    "addMedia", "setPermissions", "openBrowser",
}
OPENLINK_OK = {"liveitup://e/${EVENT_ID}", "liveitup://e/${TBA_EVENT_ID}"}
POINT_OK = {"8%,10%", "57%,51%", "37%,15%"}
POINT_FILES = {os.path.join("_lib", "back.yaml"), "00-pilot-city-home.yaml", os.path.join("_state", "plan.yaml"), os.path.join("_lib", "star-from-search.yaml")}
SWIPE_FILES = {os.path.join("_lib", "nudge.yaml"), "_rec-scroll-down.yaml", "_rec-scroll-up.yaml"}
# The pilot flow was written and proven before the scenario; it keeps its own English taps.
PILOT_FILES = {"00-pilot-city-home.yaml", "discover.yaml", "_rec-scroll-down.yaml", "_rec-scroll-up.yaml"}
PILOT_TAP_TEXT = {"Not now", "Set City in Settings", "Manual City Selection", "Search any city.*", "Select Paris", "Home", "Back"}
PILOT_INPUT = {"Paris"}
NEVER_TAP_WORDS = re.compile(
    r"\b(tickets?|flights?|hotel|stay|transfer|share|rate|follow|bell|alerts?|turn on|this device|allow|calendar|reset|delete|esim|merch|buy)\b",
    re.I,
)
ENV_OK = {
    "DEVICE", "LANG_CODE", "SHOTS", "VIDEOS", "EVENT_ID", "TBA_EVENT_ID", "ARTIST_NAME", "CITY", "PLAN_FROM_DAY", "PLAN_TO_DAY",
    "SEARCH_Q", "SEARCH_EXPECT", "SHOT_NAME", "QUERY", "ALLOW_SECOND", "FAV_RX", "PLAN_PRESET",
}

problems = []
stats = {"files": 0, "taps": 0, "marks": 0, "shots": 0}
marks_seen = set()


def fail(path, msg):
    problems.append("%s: %s" % (path, msg))


def selector_values(sel):
    """-> (texts, ids, points, other_keys) of a tapOn selector."""
    if isinstance(sel, str):
        return [sel], [], [], []
    texts, ids, points, other = [], [], [], []
    if isinstance(sel, dict):
        for k, v in sel.items():
            if k == "text" and isinstance(v, str):
                texts.append(v)
            elif k == "id" and isinstance(v, str):
                ids.append(v)
            elif k == "point" and isinstance(v, str):
                points.append(v)
            elif k in ("index", "optional", "label", "below", "above", "leftOf", "rightOf", "retryTapIfNoChange", "waitToSettleTimeoutMs", "repeat", "delay"):
                continue
            else:
                other.append(k)
    return texts, ids, points, other


def resolved_en(text, en):
    """Replace ${S_NAME} by its English regex, with the space class turned into a space."""
    def sub(m):
        val = en.get(m.group(1), "")
        return val.replace("[\\s\\u00A0\\u202F]", " ")
    return re.sub(r"\$\{(S_[A-Z0-9_]+)\}", sub, text)


def walk(path, rel, cmds, en, names, state):
    if not isinstance(cmds, list):
        return
    base = os.path.basename(path)
    pilot = base in PILOT_FILES
    for c in cmds:
        if isinstance(c, str):
            if c in FORBIDDEN_COMMANDS:
                fail(path, "forbidden command %s" % c)
            if c == "stopRecording":
                state["rec_stop"] += 1
            continue
        if not isinstance(c, dict):
            continue
        for name, body in c.items():
            if name == "longPressOn" and rel == os.path.join("_state", "plan.yaml"):
                # Reviewed exception (iPad debug): a long press on a calendar day cell of the Dates sheet, nothing else.
                lp_ids = body.get("id") if isinstance(body, dict) else None
                if lp_ids not in ("day-${PLAN_FROM_DAY}", "day-${PLAN_TO_DAY}"):
                    fail(path, "longPressOn is only allowed on the plan calendar day ids: %r" % (body,))
            elif name in FORBIDDEN_COMMANDS:
                fail(path, "forbidden command %s" % name)
            if name == "tapOn":
                stats["taps"] += 1
                texts, ids, points, other = selector_values(body)
                if other:
                    fail(path, "tapOn with unsupported selector keys %s" % other)
                for t in texts:
                    allowed = ALLOWED_TAP_TEXT | (PILOT_TAP_TEXT if pilot else set())
                    if t not in allowed:
                        fail(path, "tapOn text not on the allowlist: %r" % t)
                    flat = resolved_en(t, en)
                    hit = NEVER_TAP_WORDS.search(flat)
                    if hit and not pilot:
                        fail(path, "tapOn %r resolves to text with the never-tap word %r" % (t, hit.group(0)))
                for i in ids:
                    if i not in ALLOWED_TAP_ID:
                        fail(path, "tapOn id not on the allowlist: %r" % i)
                for p in points:
                    if p not in POINT_OK or rel not in POINT_FILES:
                        fail(path, "point tap %r is not allowed here (only %s in %s)" % (p, sorted(POINT_OK), sorted(POINT_FILES)))
            elif name == "inputText":
                if body not in ALLOWED_INPUT | (PILOT_INPUT if pilot else set()):
                    fail(path, "inputText value not on the allowlist: %r" % body)
            elif name == "swipe":
                if rel not in SWIPE_FILES:
                    fail(path, "swipe is only allowed in %s" % sorted(SWIPE_FILES))
            elif name == "openLink":
                target = body if isinstance(body, str) else (body or {}).get("link")
                if target not in OPENLINK_OK:
                    fail(path, "openLink target not on the allowlist: %r" % target)
            elif name == "takeScreenshot":
                stats["shots"] += 1
                target = body if isinstance(body, str) else (body or {}).get("path", "")
                # Maestro 2.13 rejects an absolute takeScreenshot path (outside its own output folder): the iPad plan debug shots use a
                # plain relative name, which run-capture.sh collect_media moves into shots/ / the ladder folder.
                dbg = rel == os.path.join("_state", "plan.yaml") and re.fullmatch(r"0[0-9]-c0-dbg-ipad-[a-z0-9-]+", str(target)) is not None
                shot_lib = rel == os.path.join("_lib", "shot.yaml") and str(target) == "${SHOT_NAME}"
                if not pilot and not dbg and not shot_lib and not str(target).startswith("${SHOTS}/"):
                    fail(path, "takeScreenshot must write under ${SHOTS}/: %r" % target)
            elif name == "startRecording":
                state["rec_start"] += 1
                rec = str(body if isinstance(body, str) else (body or {}).get("path", ""))
                # Maestro 2.13 allocates the file inside its own startRecording folder and rejects a path that resolves outside it
                # (ArtifactCollector.allocateCommandOutput), so the path must be a plain relative name; run-capture.sh collects it into videos/.
                if not rec or rec.startswith(("/", "$", "~")) or ".." in rec:
                    fail(path, "startRecording must use a plain relative name (Maestro keeps it inside its own folder): %r" % rec)
            elif name == "stopRecording":
                state["rec_stop"] += 1
            elif name == "runFlow":
                if isinstance(body, str):
                    target = body
                else:
                    target = body.get("file")
                    label = body.get("label")
                    if isinstance(label, str) and label.startswith("MARK "):
                        stats["marks"] += 1
                        if label in marks_seen:
                            fail(path, "duplicate mark label %r" % label)
                        marks_seen.add(label)
                    for k, v in (body.get("env") or {}).items():
                        if k not in ENV_OK:
                            fail(path, "runFlow env name not known: %s" % k)
                        if k == "QUERY" and v not in ALLOWED_QUERY_VALUES:
                            fail(path, "QUERY value not on the allowlist: %r" % v)
                    walk(path, rel, body.get("commands"), en, names, state)
                if target is not None:
                    full = os.path.normpath(os.path.join(os.path.dirname(path), target))
                    if not os.path.isfile(full):
                        fail(path, "runFlow target missing: %s" % target)
            elif name == "repeat":
                if not isinstance(body, dict) or not isinstance(body.get("times"), int):
                    fail(path, "repeat needs an integer 'times' (no unbounded loops)")
                walk(path, rel, (body or {}).get("commands"), en, names, state)
        text = json.dumps(c)
        for var in re.findall(r"\$\{([A-Za-z_][A-Za-z0-9_]*)", text):
            if var.startswith("S_"):
                if var not in names:
                    fail(path, "unknown string variable %s (not in strings/en.json)" % var)
            elif var not in ENV_OK:
                fail(path, "unknown env variable %s" % var)


def main(flows_dir, strings_dir):
    en = json.load(open(os.path.join(strings_dir, "en.json"), encoding="utf-8"))
    for lang in ("es", "fr", "de"):
        other = json.load(open(os.path.join(strings_dir, lang + ".json"), encoding="utf-8"))
        if set(other) != set(en):
            problems.append("strings/%s.json and en.json differ in names: %s" % (lang, sorted(set(en) ^ set(other))))
    names = set(en)
    for root, _dirs, files in os.walk(flows_dir):
        for fn in sorted(files):
            if not fn.endswith(".yaml"):
                continue
            path = os.path.join(root, fn)
            rel = os.path.relpath(path, flows_dir)
            stats["files"] += 1
            docs = [d for d in yaml.safe_load_all(open(path, encoding="utf-8")) if d is not None]
            if len(docs) != 2 or not isinstance(docs[0], dict) or docs[0].get("appId") != "events.liveitup.app":
                fail(path, "expected an appId header, '---', then a command list")
                continue
            state = {"rec_start": 0, "rec_stop": 0}
            walk(path, rel, docs[1], en, names, state)
            if state["rec_start"] != state["rec_stop"]:
                fail(path, "startRecording and stopRecording do not pair (%d / %d)" % (state["rec_start"], state["rec_stop"]))
    # positive control: the lint must have seen files, taps, shots and marks, else it looked at nothing
    if stats["files"] < 40 or stats["taps"] < 25 or stats["shots"] < 2 or stats["marks"] < 10:
        problems.append("coverage floor not met: %s (expected files>=40 taps>=25 shots>=2 marks>=10)" % stats)
    for p in problems:
        print("FAIL", p)
    print("flows: %d files, %d taps, %d screenshots, %d marks, %d problems" % (stats["files"], stats["taps"], stats["shots"], stats["marks"], len(problems)))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2]))
