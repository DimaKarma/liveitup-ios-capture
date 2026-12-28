"""Picks the simulator runtime and device type for a device frame from `xcrun simctl list -j` (read on stdin).

  pick_device.py iphone-69 < simctl.json   -> iPhone 17 Pro Max, else iPhone 16 Pro Max  (raw frame 1320x2868)
  pick_device.py ipad-13   < simctl.json   -> iPad Pro 13-inch (newest chip name first)    (raw frame 2064x2752, portrait)
  pick_device.py iphone-duo < simctl.json -> iPhone Duo on an iOS 27.1 runtime (no other version: the probe's fold helper is proven there)
  pick_device.py --selftest

Prints one line, tab separated: <runtime identifier> <runtime name> <device type identifier> <device type name>. Exit 1 when the
runner offers none: the run stops with a reason instead of silently shooting another device (audit F9).
"""
import io
import json
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

IPHONE_WANTED = [
    "com.apple.CoreSimulator.SimDeviceType.iPhone-17-Pro-Max",
    "com.apple.CoreSimulator.SimDeviceType.iPhone-16-Pro-Max",
]


def version(runtime):
    return tuple(int(x) for x in runtime.get("version", "0").split(".") if x.isdigit())


def pick(data, device):
    runtimes = [r for r in data.get("runtimes", []) if r.get("isAvailable") and r.get("platform", "iOS") == "iOS"]
    runtimes.sort(key=version, reverse=True)
    if device == "iphone-69":
        for wanted in IPHONE_WANTED:
            for r in runtimes:
                for t in r.get("supportedDeviceTypes", []):
                    if t["identifier"] == wanted:
                        return r["identifier"], r["name"], t["identifier"], t.get("name", wanted)
        return None
    if device == "ipad-13":
        for r in runtimes:
            cands = [t for t in r.get("supportedDeviceTypes", []) if t.get("name", "").startswith("iPad Pro 13-inch")]
            if cands:
                # newest chip first by name ("(M5)" sorts after "(M4)"), then the shorter identifier (the base memory variant)
                cands.sort(key=lambda t: (t["name"], -len(t["identifier"])), reverse=True)
                t = cands[0]
                return r["identifier"], r["name"], t["identifier"], t["name"]
        return None
    if device == "iphone-duo":
        for r in runtimes:
            if version(r)[:2] != (27, 1):
                continue
            for t in r.get("supportedDeviceTypes", []):
                if t.get("name") == "iPhone Duo":
                    return r["identifier"], r["name"], t["identifier"], t["name"]
        return None
    return None


def selftest():
    def rt(ver, types):
        return {"identifier": "com.apple.CoreSimulator.SimRuntime.iOS-%s" % ver.replace(".", "-"), "name": "iOS " + ver, "version": ver,
                "isAvailable": True, "platform": "iOS", "supportedDeviceTypes": types}
    ip17 = {"identifier": IPHONE_WANTED[0], "name": "iPhone 17 Pro Max"}
    ip16 = {"identifier": IPHONE_WANTED[1], "name": "iPhone 16 Pro Max"}
    m4 = {"identifier": "com.apple.CoreSimulator.SimDeviceType.iPad-Pro-13-inch-M4-8GB", "name": "iPad Pro 13-inch (M4)"}
    m5 = {"identifier": "com.apple.CoreSimulator.SimDeviceType.iPad-Pro-13-inch-M5-8GB", "name": "iPad Pro 13-inch (M5)"}
    air = {"identifier": "com.apple.CoreSimulator.SimDeviceType.iPad-Air-13-inch-M3", "name": "iPad Air 13-inch (M3)"}
    data = {"runtimes": [rt("18.5", [ip16, m4]), rt("26.0", [ip17, ip16, m4, m5, air]), {**rt("27.0", [ip17]), "isAvailable": False}]}
    duo = {"identifier": "com.apple.CoreSimulator.SimDeviceType.iPhone-Duo", "name": "iPhone Duo"}
    folds = {"runtimes": [rt("27.2", [duo]), rt("27.1", [duo])]}
    bad = 0
    for label, got, want in (
        ("iphone-duo takes 27.1, not the newer runtime", pick(folds, "iphone-duo"), ("com.apple.CoreSimulator.SimRuntime.iOS-27-1", "iOS 27.1", duo["identifier"], "iPhone Duo")),
        ("a runner with no 27.1 Duo gives None", pick({"runtimes": [rt("27.2", [duo])]}, "iphone-duo"), None),
        ("iphone-69 takes the iPhone 17 on the newest available runtime", pick(data, "iphone-69"), ("com.apple.CoreSimulator.SimRuntime.iOS-26-0", "iOS 26.0", IPHONE_WANTED[0], "iPhone 17 Pro Max")),
        ("ipad-13 takes the newest chip name", pick(data, "ipad-13"), ("com.apple.CoreSimulator.SimRuntime.iOS-26-0", "iOS 26.0", m5["identifier"], m5["name"])),
        ("a runner with no 13-inch iPad gives None", pick({"runtimes": [rt("26.0", [ip17, air])]}, "ipad-13"), None),
        ("an unknown device gives None", pick(data, "ipad-11"), None),
    ):
        ok = got == want
        bad += 0 if ok else 1
        print(("ok   " if ok else "FAIL ") + label)
    print("selftest: %d failures" % bad)
    return 1 if bad else 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        sys.exit(selftest())
    found = pick(json.load(sys.stdin), sys.argv[1] if len(sys.argv) > 1 else "")
    if found is None:
        sys.exit(1)
    print("\t".join(found))
