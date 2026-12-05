"""Writes manifest.json for a capture run. Called by run-capture.sh on every exit path, so it must never raise: a field it cannot read
becomes the string "unavailable: <reason>", not a missing file. Everything arrives as M_* environment variables; the output folder is M_OUT.

The `expected_effects` block is what RUN-EFFECTS.md says the mode calls, NOT a measurement ("measured": false). The measured numbers
come from the before/after SELECTs in sql/.
"""
import hashlib
import json
import os
import subprocess

out = os.environ["M_OUT"]
env = os.environ


def read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:  # never raise from here
        return "unavailable: %s" % e


def sh(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=30).stdout.strip()
    except Exception as e:
        return "unavailable: %s" % e


files = {}
for root, _dirs, names in os.walk(out):
    for n in sorted(names):
        p = os.path.join(root, n)
        rel = os.path.relpath(p, out).replace(os.sep, "/")
        if rel in ("manifest.json", "SHA256SUMS", "run.log"):
            continue
        h = hashlib.sha256()
        try:
            with open(p, "rb") as f:
                for chunk in iter(lambda: f.read(1 << 20), b""):
                    h.update(chunk)
            files[rel] = h.hexdigest()
        except Exception as e:
            files[rel] = "unavailable: %s" % e

flow = env.get("M_FLOW", "")
ladder_max = int(env["M_LADDER_MAX"]) if env.get("M_LADDER_MAX", "").isdigit() else 0
if flow in ("full-frames", "full-video"):
    artist_calls = {"Lakeview": 2, "John Scofield": 1, "TWRP": 1}
elif flow == "discover-ladder" and ladder_max >= 8:
    artist_calls = {"Lakeview": 2, "John Scofield": 1, "TWRP": 1}
elif flow == "discover-ladder" and ladder_max >= 5:
    artist_calls = {"Lakeview": 1, "John Scofield": 0, "TWRP": 0}
else:
    artist_calls = {"Lakeview": 0, "John Scofield": 0, "TWRP": 0}

groups = []
try:
    with open(os.path.join(out, "groups.tsv"), encoding="utf-8") as f:
        for line in f:
            name, start, end, rc = line.rstrip("\n").split("\t")
            groups.append({"group": name, "start_utc": start, "end_utc": end, "exit_code": int(rc)})
except Exception:
    groups = []

manifest = {
    "result": "pass" if env.get("M_RC", "1") == "0" else "fail",
    "exit_code": int(env.get("M_RC", "1")),
    "fail_reason": env.get("M_REASON", ""),
    "started_utc": env.get("M_STARTED", ""),
    "ended_utc": env.get("M_ENDED", ""),
    "device_frame": env.get("M_DEVICE", ""),
    "simulator_udid": env.get("M_UDID", ""),
    "simulator_device_type": env.get("M_DEVTYPE", ""),
    "simulator_runtime": env.get("M_RUNTIME", ""),
    "xcodebuild": sh(["xcodebuild", "-version"]),
    "maestro_version": env.get("M_MAESTRO", ""),
    "flow": flow,
    "ladder_max": ladder_max,
    "lang": env.get("M_LANG", ""),
    "locale": env.get("M_LOCALE", ""),
    "expect_version": env.get("M_VERSION", ""),
    "artifact_sha256": env.get("M_ART_SHA", ""),
    "app_launches": 1,
    "groups": groups,
    "facts": {k: env.get("M_FACT_" + k, "") for k in ("EVENT_ID", "ARTIST_NAME", "CITY", "PLAN_FROM_DAY", "PLAN_TO_DAY", "SEARCH_Q", "SHOOT_DAY", "RELEASE_DAY", "MARGIN_DAYS")},
    "allow_effects": env.get("M_ALLOW_EFFECTS", ""),
    "hardware_keyboard_step": env.get("M_HWKB", "not attempted"),
    "deadline": {"seconds_allowed": env.get("M_DEADLINE_SECS", ""), "seconds_used": env.get("M_ELAPSED", "")},
    "frames_report": read_json(os.path.join(out, "frames-report.json")) if os.path.exists(os.path.join(out, "frames-report.json")) else "not produced",
    "video_offsets": read_json(os.path.join(out, "videos", "offsets.json")) if os.path.exists(os.path.join(out, "videos", "offsets.json")) else "not produced",
    "expected_effects": {
        "measured": False,
        "see": "RUN-EFFECTS.md",
        "artist_events_calls_that_write": artist_calls,
        "other_artist_pages_opened": 0,
        "taps_on_ticket_follow_bell_alerts_share_this_device_allow": 0,
    },
    "push_optin_steps_taken": 0,
    "file_sha256": files,
    "run_log": "run.log (not hashed: it is still being written)",
}
with open(os.path.join(out, "manifest.json"), "w", encoding="utf-8", newline="\n") as f:
    json.dump(manifest, f, indent=2, sort_keys=True)
    f.write("\n")
