"""Turns the MARK labels of a video run into offsets in seconds from the start of each recording (audit F3).

The flows put a label 'MARK <segment>-<phase>' on the FIRST command of each phase, so a mark's timestamp is the START of that phase.
Maestro writes every executed command with a timestamp into commands-*.json inside the --debug-output folder (the runner script copies
that folder into diagnostics/maestro-debug). The recording of a segment begins when its startRecording command has completed
(timestamp + duration), so   offset = mark.timestamp - (startRecording.timestamp + startRecording.duration).

  marks_to_offsets.py <commands.json> [<commands.json> ...] --out offsets.json
  marks_to_offsets.py --selftest

UNVERIFIED against a real Maestro 2.13.0 file until the first video run: the field names below are the documented shape (a list of
{"command": {"<type>Command": {...}}, "metadata": {"timestamp": ms, "duration": ms}}). The script FAILS when it finds no startRecording or no
mark, so a changed shape is loud, never an empty offsets file. As an independent cross-check VIDEO.md section 3 gives the scene-change
method: every phase boundary is a visible change, so ffmpeg's scene score peaks at the mark offsets.
"""
import io
import json
import re
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
MARK = re.compile(r"^MARK ([a-c])-([a-z0-9-]+)$")


def command_type_and_body(command):
    """{'startRecordingCommand': {...}} -> ('startrecordingcommand', {...})"""
    if not isinstance(command, dict) or not command:
        return "", {}
    key = next(iter(command))
    body = command[key] if isinstance(command[key], dict) else {}
    return key.lower(), body


def collect(entries):
    """-> (starts, marks): starts = [(timestamp_ms, duration_ms)], marks = [(timestamp_ms, segment, phase)] in execution order."""
    events = []
    for e in entries:
        meta = e.get("metadata", {}) if isinstance(e, dict) else {}
        ts = meta.get("timestamp")
        if ts is None:
            continue
        kind, body = command_type_and_body(e.get("command"))
        if "startrecording" in kind:
            events.append(("start", int(ts), int(meta.get("duration") or 0), None))
            continue
        label = body.get("label") if isinstance(body, dict) else None
        if isinstance(label, str):
            m = MARK.match(label.strip())
            if m:
                events.append(("mark", int(ts), 0, (m.group(1), m.group(2))))
    return events


def offsets(entries):
    events = collect(entries)
    starts = [e for e in events if e[0] == "start"]
    if not starts:
        raise SystemExit("no startRecording command found: the commands file has another shape, or the run recorded nothing")
    out, current = {}, None
    for kind, ts, dur, tag in events:
        if kind == "start":
            current = {"t0_ms": ts + dur, "marks": {}}
            out["seg-%s" % "abc"[len(out)]] = current
        else:
            if current is None:
                raise SystemExit("mark %s%s before any startRecording" % tag)
            seg_letter, phase = tag
            want = "abc"[len(out) - 1]
            if seg_letter != want:
                raise SystemExit("mark '%s-%s' was executed inside recording %s" % (seg_letter, phase, want))
            current["marks"][phase] = round((ts - current["t0_ms"]) / 1000.0, 3)
    if not any(s["marks"] for s in out.values()):
        raise SystemExit("recordings found but no MARK label: the label key is not where this script looks")
    return {k: {"marks_s": v["marks"]} for k, v in out.items()}


def selftest():
    fixture = [
        {"command": {"startRecordingCommand": {"path": "x/seg-a-en"}}, "metadata": {"timestamp": 1000, "duration": 600}},
        {"command": {"runFlowCommand": {"label": "MARK a-hook-start"}}, "metadata": {"timestamp": 1700, "duration": 1000}},
        {"command": {"runFlowCommand": {"label": "MARK a-tap-plan-trip"}}, "metadata": {"timestamp": 9100, "duration": 500}},
        {"command": {"runFlowCommand": {"label": "MARK a-nudge"}}, "metadata": {"timestamp": 16100, "duration": 3000}},
        {"command": {"stopRecordingCommand": {}}, "metadata": {"timestamp": 19200, "duration": 100}},
        {"command": {"startRecordingCommand": {"path": "x/seg-b-en"}}, "metadata": {"timestamp": 20000, "duration": 400}},
        {"command": {"runFlowCommand": {"label": "MARK b-tap-total"}}, "metadata": {"timestamp": 22400, "duration": 700}},
    ]
    got = offsets(fixture)
    ok = (
        got["seg-a"]["marks_s"] == {"hook-start": 0.1, "tap-plan-trip": 7.5, "nudge": 14.5}
        and got["seg-b"]["marks_s"] == {"tap-total": 2.0}
    )
    print(("ok   " if ok else "FAIL ") + "offsets of a two-segment fixture: %s" % json.dumps(got, sort_keys=True))
    bad = 0 if ok else 1
    for label, entries in (
        ("no startRecording is refused", [fixture[1]]),
        ("recordings without a mark are refused", [fixture[0], fixture[4]]),
        ("a mark of segment b inside recording a is refused", [fixture[0], {"command": {"runFlowCommand": {"label": "MARK b-x"}}, "metadata": {"timestamp": 5000}}]),
    ):
        try:
            offsets(entries)
            print("FAIL " + label)
            bad += 1
        except SystemExit:
            print("ok   " + label)
    print("selftest: %d failures" % bad)
    return 1 if bad else 0


def main(argv):
    if "--selftest" in argv:
        return selftest()
    if "--out" not in argv:
        sys.exit("usage: marks_to_offsets.py <commands.json> [...] --out offsets.json")
    out_path = argv[argv.index("--out") + 1]
    files = [a for a in argv if a != "--out" and a != out_path]
    entries = []
    for p in files:
        data = json.load(open(p, encoding="utf-8"))
        entries += data if isinstance(data, list) else []
    result = offsets(entries)
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(result, f, indent=1, sort_keys=True)
        f.write("\n")
    print("offsets written for %d segment(s)" % len(result))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
