"""Reads and checks scripts/ios-capture/facts.env (audit F6). Never `source`s the file: a value is a string, not shell text.

Modes
  check_facts.py <facts.env> <sql_dir>            structure check (CI, no dates required): keys, formats, plan window, SQL literals are dates
  check_facts.py <facts.env> <sql_dir> --live     the shoot-day gate: SHOOT_DAY equals today's UTC date, RELEASE_DAY is a date on or after it,
                                                  the plan window is at least MARGIN_DAYS after RELEASE_DAY, and the dates and the margin
                                                  written in the SQL files equal the facts
  ... --emit                                      also print KEY=VALUE lines (validated values only) for run-capture.sh to turn into -e args
Exit code 1 on any problem; every problem is printed.
"""
import datetime
import io
import re
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
SAFE_TEXT = re.compile(r"^[A-Za-z0-9 .*()|_+?-]{1,60}$")
REQUIRED = ["EVENT_ID", "TBA_EVENT_ID", "ARTIST_NAME", "CITY", "PLAN_FROM_DAY", "PLAN_TO_DAY", "SEARCH_Q", "SEARCH_EXPECT", "SHOOT_DAY", "RELEASE_DAY", "MARGIN_DAYS", "SHOW_DAYS"]
EMIT = ["EVENT_ID", "TBA_EVENT_ID", "ARTIST_NAME", "CITY", "PLAN_FROM_DAY", "PLAN_TO_DAY", "SEARCH_Q", "SEARCH_EXPECT"]


def parse(path):
    facts = {}
    problems = []
    for n, line in enumerate(open(path, encoding="utf-8").read().splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if "=" not in line:
            problems.append("%s:%d: not KEY=VALUE" % (path, n))
            continue
        k, v = line.split("=", 1)
        if k in facts:
            problems.append("%s:%d: duplicate key %s" % (path, n, k))
        facts[k] = v
    return facts, problems


def as_date(value):
    return datetime.date.fromisoformat(value) if DATE.match(value) else None


def main(argv):
    live = "--live" in argv
    emit = "--emit" in argv
    args = [a for a in argv if not a.startswith("--")]
    facts_path, sql_dir = args[0], args[1]
    facts, problems = parse(facts_path)
    for k in REQUIRED:
        if k not in facts:
            problems.append("missing key %s" % k)
    if problems:
        for p in problems:
            print("FAIL", p)
        return 1
    if not UUID.match(facts["EVENT_ID"]):
        problems.append("EVENT_ID is not a lowercase uuid")
    if not UUID.match(facts["TBA_EVENT_ID"]):
        problems.append("TBA_EVENT_ID is not a lowercase uuid")
    if not all(DATE.match(d) for d in facts["SHOW_DAYS"].split(",")):
        problems.append("SHOW_DAYS must be YYYY-MM-DD days, separated by a comma")
    for k in ("ARTIST_NAME", "CITY", "SEARCH_Q", "SEARCH_EXPECT"):
        if not SAFE_TEXT.match(facts[k]):
            problems.append("%s has characters outside the safe set" % k)
    frm, to = as_date(facts["PLAN_FROM_DAY"]), as_date(facts["PLAN_TO_DAY"])
    if frm is None or to is None:
        problems.append("PLAN_FROM_DAY / PLAN_TO_DAY must be YYYY-MM-DD")
    elif not (0 <= (to - frm).days <= 6):
        problems.append("plan window is %d days apart; the app allows at most 7 days (6 apart)" % (to - frm).days)
    if not facts["MARGIN_DAYS"].isdigit() or not (1 <= int(facts["MARGIN_DAYS"]) <= 120):
        problems.append("MARGIN_DAYS must be a number from 1 to 120")
    # the plan window literals in s2 must be the facts
    s2_from = re.findall(r"date '(\d{4}-\d{2}-\d{2})'\s*--\s*PLAN_FROM_DAY", open(sql_dir + "/s2-plan-window.sql", encoding="utf-8").read())
    s2_to = re.findall(r"date '(\d{4}-\d{2}-\d{2})'\s*--\s*PLAN_TO_DAY", open(sql_dir + "/s2-plan-window.sql", encoding="utf-8").read())
    s1 = open(sql_dir + "/s1-shootday-artists.sql", encoding="utf-8").read()
    s1_rel = re.findall(r"date '(\d{4}-\d{2}-\d{2})' as release_day,\s*--\s*RELEASE_DAY", s1)
    s1_margin = re.findall(r"(\d+) as margin_days\s*--\s*MARGIN_DAYS", s1)
    for label, hits in (("s2 PLAN_FROM_DAY", s2_from), ("s2 PLAN_TO_DAY", s2_to), ("s1 RELEASE_DAY", s1_rel), ("s1 MARGIN_DAYS", s1_margin)):
        if len(hits) != 1:
            problems.append("sql marker '%s' found %d times (expected exactly 1)" % (label, len(hits)))
    if len(s2_from) == 1 and s2_from[0] != facts["PLAN_FROM_DAY"]:
        problems.append("sql/s2 PLAN_FROM_DAY %s differs from facts %s" % (s2_from[0], facts["PLAN_FROM_DAY"]))
    if len(s2_to) == 1 and s2_to[0] != facts["PLAN_TO_DAY"]:
        problems.append("sql/s2 PLAN_TO_DAY %s differs from facts %s" % (s2_to[0], facts["PLAN_TO_DAY"]))
    if live:
        today = datetime.datetime.now(datetime.timezone.utc).date()
        shoot, rel = as_date(facts["SHOOT_DAY"]), as_date(facts["RELEASE_DAY"])
        if shoot is None:
            problems.append("SHOOT_DAY is %r: set it to today's UTC date after the SELECTs were read" % facts["SHOOT_DAY"])
        elif shoot != today:
            problems.append("SHOOT_DAY %s is not today's UTC date %s: the shoot-day SELECTs are stale" % (shoot, today))
        if rel is None:
            problems.append("RELEASE_DAY is %r: set it to the day the build goes live" % facts["RELEASE_DAY"])
        else:
            if shoot is not None and rel < shoot:
                problems.append("RELEASE_DAY %s is before SHOOT_DAY %s" % (rel, shoot))
            margin = int(facts["MARGIN_DAYS"]) if facts["MARGIN_DAYS"].isdigit() else 28
            if frm is not None and (frm - rel).days < margin:
                problems.append("the plan window starts %d days after RELEASE_DAY; the margin is %d" % ((frm - rel).days, margin))
            if len(s1_rel) == 1 and s1_rel[0] != facts["RELEASE_DAY"]:
                problems.append("sql/s1 RELEASE_DAY %s differs from facts %s" % (s1_rel[0], facts["RELEASE_DAY"]))
            if len(s1_margin) == 1 and s1_margin[0] != facts["MARGIN_DAYS"]:
                problems.append("sql/s1 MARGIN_DAYS %s differs from facts %s" % (s1_margin[0], facts["MARGIN_DAYS"]))
    for p in problems:
        print("FAIL", p)
    if emit and not problems:
        for k in EMIT:
            print("FACT %s=%s" % (k, facts[k]))
        for k in ("SHOOT_DAY", "RELEASE_DAY", "MARGIN_DAYS", "SHOW_DAYS"):
            print("FACT %s=%s" % (k, facts[k]))
    print("facts: %s, %d problems" % ("live" if live else "structure", len(problems)))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
