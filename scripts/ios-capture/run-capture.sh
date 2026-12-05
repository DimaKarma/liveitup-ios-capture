#!/usr/bin/env bash
# Live it UP: drive a prebuilt iOS SIMULATOR build on a macOS runner and collect raw captures.
# Called by .github/workflows/ios-sim-capture.yml. Inputs arrive ONLY as environment variables (IN_*),
# are validated here, and are never interpolated into shell text by the workflow.
# Rules and rollback: scripts/ios-capture/README.md.
set -euo pipefail

# ---- pinned tooling -------------------------------------------------------------------------------------
# Maestro cli-2.13.0 (latest stable release read from the GitHub API on 2026-12-05). The asset digest
# published by GitHub and the checksums_sha256.txt of the same release agree on this value.
MAESTRO_VERSION="2.13.0"
MAESTRO_URL="https://github.com/mobile-dev-inc/maestro/releases/download/cli-${MAESTRO_VERSION}/maestro.zip"
MAESTRO_SHA256="ccc536679ed35e3a84b7e9e5c364f2371204c291fb331fec8c00e3e496dda5ff"

BUNDLE_ID="events.liveitup.app"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

OUT_DIR="${OUT_DIR:?OUT_DIR is required}"
WORK_DIR="${WORK_DIR:?WORK_DIR is required}"
mkdir -p "$OUT_DIR" "$WORK_DIR"
exec > >(tee -a "$OUT_DIR/run.log") 2>&1

STARTED_UTC="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
UDID=""
SIM_STARTED=0
FLOW_DONE=""
FAIL_REASON=""

now_utc() { date -u +%Y-%m-%dT%H:%M:%SZ; }
log() { echo "[$(now_utc)] $*"; }
die() { FAIL_REASON="$*"; echo "FAIL: $*" >&2; exit 1; }

# Diagnostics are copied on every exit path, success or not.
collect_diagnostics() {
  local rc=$?
  set +e
  log "exit code $rc ${FAIL_REASON:+(reason: $FAIL_REASON)}"
  mkdir -p "$OUT_DIR/diagnostics"
  xcodebuild -version > "$OUT_DIR/diagnostics/xcodebuild-version.txt" 2>&1
  xcrun simctl list > "$OUT_DIR/diagnostics/simctl-list.txt" 2>&1
  xcrun simctl list -j > "$OUT_DIR/diagnostics/simctl-list.json" 2>&1
  [ -d "$WORK_DIR/maestro-debug" ] && cp -R "$WORK_DIR/maestro-debug" "$OUT_DIR/diagnostics/maestro-debug"
  [ -d "$HOME/.maestro/tests" ] && cp -R "$HOME/.maestro/tests" "$OUT_DIR/diagnostics/maestro-tests"
  if [ -n "$UDID" ] && [ "$SIM_STARTED" = "1" ]; then
    # A last frame is evidence even when the flow failed.
    xcrun simctl io "$UDID" screenshot --type=png "$OUT_DIR/diagnostics/last-frame.png" > /dev/null 2>&1
    xcrun simctl status_bar "$UDID" clear > /dev/null 2>&1
    xcrun simctl shutdown "$UDID" > /dev/null 2>&1
  fi
  write_manifest "$rc"
  ( cd "$OUT_DIR" && find . -type f ! -name SHA256SUMS ! -name run.log -print0 | sort -z | xargs -0 shasum -a 256 > SHA256SUMS )
  return 0
}
trap collect_diagnostics EXIT

write_manifest() {
  local rc="$1"
  # run.log keeps growing after this point, so it is listed by name only and left out of the hashes.
  M_RC="$rc" M_REASON="$FAIL_REASON" M_STARTED="$STARTED_UTC" M_ENDED="$(now_utc)" M_UDID="$UDID" \
  M_FLOW="${IN_FLOW:-}" M_LANG="${IN_LANG:-}" M_DEVICE="${IN_DEVICE:-}" M_VERSION="${IN_EXPECT_VERSION:-}" \
  M_ART_SHA="${IN_ARTIFACT_SHA256:-}" M_RUNTIME="${RUNTIME_NAME:-}" M_DEVTYPE="${DEVICE_TYPE_ID:-}" \
  M_MAESTRO="$MAESTRO_VERSION" M_OUT="$OUT_DIR" \
  python3 -I - <<'PY'
import hashlib, json, os, subprocess
out = os.environ["M_OUT"]
files = {}
for root, _dirs, names in os.walk(out):
    for n in sorted(names):
        p = os.path.join(root, n)
        rel = os.path.relpath(p, out).replace(os.sep, "/")
        if rel in ("manifest.json", "SHA256SUMS", "run.log"):
            continue
        h = hashlib.sha256()
        with open(p, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        files[rel] = h.hexdigest()
def sh(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=30).stdout.strip()
    except Exception as e:
        return "unavailable: %s" % e
flow = os.environ["M_FLOW"]
manifest = {
    "result": "pass" if os.environ["M_RC"] == "0" else "fail",
    "exit_code": int(os.environ["M_RC"]),
    "fail_reason": os.environ["M_REASON"],
    "started_utc": os.environ["M_STARTED"],
    "ended_utc": os.environ["M_ENDED"],
    "device_frame": os.environ["M_DEVICE"],
    "simulator_udid": os.environ["M_UDID"],
    "simulator_device_type": os.environ["M_DEVTYPE"],
    "simulator_runtime": os.environ["M_RUNTIME"],
    "xcodebuild": sh(["xcodebuild", "-version"]),
    "maestro_version": os.environ["M_MAESTRO"],
    "flow": flow,
    "lang": os.environ["M_LANG"],
    "expect_version": os.environ["M_VERSION"],
    "artifact_sha256": os.environ["M_ART_SHA"],
    "app_launches": 1,
    # Counted screen mounts that move production counters (PLAN-v2 item 4). The pilot opens Home only.
    "counted_screens": {"home": 1 if flow != "" else 0, "event_detail": 0, "artist_profile": 0, "announcement": 0},
    "push_optin_steps": 0,
    # User-equivalent traffic: Home reads and may write the nearby cache (PLAN-final item 2).
    "external_calls": ["api.liveitup.events (Home nearby feed)", "geocoding-api.open-meteo.com (city search)"],
    "file_sha256": files,
    "run_log": "run.log (not hashed: it is still being written)",
}
with open(os.path.join(out, "manifest.json"), "w") as f:
    json.dump(manifest, f, indent=2, sort_keys=True)
    f.write("\n")
PY
}

# ---- 1. validate inputs ---------------------------------------------------------------------------------
log "validating inputs"
URL="${IN_ARTIFACT_URL:-}"
SHA="${IN_ARTIFACT_SHA256:-}"
[[ "$URL" =~ ^https://expo\.dev/artifacts/eas/[A-Za-z0-9._-]+\.tar\.gz$ ]] || die "artifact_url does not match https://expo.dev/artifacts/eas/<name>.tar.gz"
[[ "$SHA" =~ ^[0-9a-f]{64}$ ]] || die "artifact_sha256 must be 64 lowercase hex characters"
[[ "${IN_EXPECT_VERSION:-}" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "expect_version must look like 1.5.2"
case "${IN_DEVICE:-}" in iphone-69) ;; *) die "device not in allowlist: iphone-69" ;; esac
case "${IN_LANG:-}" in en | es | fr | fr-CA) ;; *) die "lang not in allowlist: en es fr fr-CA" ;; esac
case "${IN_FLOW:-}" in discover | 00-pilot-city-home) ;; *) die "flow not in allowlist: discover 00-pilot-city-home" ;; esac
# The pilot flow taps English strings, so it runs in English only.
if [ "$IN_FLOW" != "discover" ] && [ "$IN_LANG" != "en" ]; then
  die "flow $IN_FLOW has English strings only; use lang=en or flow=discover"
fi
case "$IN_LANG" in
  en) LOCALE="en_US" ;;
  es) LOCALE="es_ES" ;;
  fr) LOCALE="fr_FR" ;;
  fr-CA) LOCALE="fr_CA" ;;
esac
FLOW_FILE="$SCRIPT_DIR/flows/$IN_FLOW.yaml"
[ -f "$FLOW_FILE" ] || die "flow file missing: $FLOW_FILE"

# ---- 2. environment facts -------------------------------------------------------------------------------
log "runner: $(sw_vers -productName) $(sw_vers -productVersion), arch $(uname -m)"
xcodebuild -version
xcrun simctl list runtimes
xcrun simctl list devicetypes | grep -i "iPhone 1[67] Pro Max" || true
java -version 2>&1 || true

# ---- 3. download and verify the app ---------------------------------------------------------------------
ART_DIR="$WORK_DIR/artifact"
APP_DIR="$WORK_DIR/app"
rm -rf "$ART_DIR" "$APP_DIR"
mkdir -p "$ART_DIR" "$APP_DIR"
log "downloading the app artifact"
curl --fail --silent --show-error --location --retry 3 --retry-delay 5 --proto '=https' --max-time 600 \
  --output "$ART_DIR/app.tar.gz" "$URL" || die "artifact download failed"
ACTUAL_SHA="$(shasum -a 256 "$ART_DIR/app.tar.gz" | awk '{print $1}')"
log "artifact size $(stat -f%z "$ART_DIR/app.tar.gz") bytes, sha256 $ACTUAL_SHA"
[ "$ACTUAL_SHA" = "$SHA" ] || die "artifact sha256 mismatch (expected $SHA)"
tar -xzf "$ART_DIR/app.tar.gz" -C "$APP_DIR" || die "artifact is not a readable tar.gz"
APP_PATH=""
while IFS= read -r p; do
  [ -n "$APP_PATH" ] && die "more than one .app in the artifact"
  APP_PATH="$p"
done < <(find "$APP_DIR" -maxdepth 3 -type d -name '*.app')
[ -n "$APP_PATH" ] || die "no .app in the artifact"
PLIST="$APP_PATH/Info.plist"
pb() { /usr/libexec/PlistBuddy -c "Print :$1" "$PLIST"; }
[ "$(pb CFBundleIdentifier)" = "$BUNDLE_ID" ] || die "bundle id is not $BUNDLE_ID"
[ "$(pb DTPlatformName)" = "iphonesimulator" ] || die "DTPlatformName is not iphonesimulator"
APP_VERSION="$(pb CFBundleShortVersionString)"
[ "$APP_VERSION" = "$IN_EXPECT_VERSION" ] || die "version $APP_VERSION, expected $IN_EXPECT_VERSION"
log "app ok: $BUNDLE_ID $APP_VERSION build $(pb CFBundleVersion), MinimumOSVersion $(pb MinimumOSVersion)"

# ---- 4. Maestro (pinned release zip, checked before it is unpacked) -------------------------------------
MAESTRO_DIR="$WORK_DIR/maestro-dist"
rm -rf "$MAESTRO_DIR"
mkdir -p "$MAESTRO_DIR"
log "downloading Maestro $MAESTRO_VERSION"
curl --fail --silent --show-error --location --retry 3 --retry-delay 5 --proto '=https' --max-time 900 \
  --output "$MAESTRO_DIR/maestro.zip" "$MAESTRO_URL" || die "Maestro download failed"
GOT_MAESTRO="$(shasum -a 256 "$MAESTRO_DIR/maestro.zip" | awk '{print $1}')"
[ "$GOT_MAESTRO" = "$MAESTRO_SHA256" ] || die "Maestro sha256 mismatch ($GOT_MAESTRO)"
unzip -q "$MAESTRO_DIR/maestro.zip" -d "$MAESTRO_DIR/unpacked"
export PATH="$MAESTRO_DIR/unpacked/maestro/bin:$PATH"
export MAESTRO_CLI_NO_ANALYTICS=1
export MAESTRO_DRIVER_STARTUP_TIMEOUT=180000
if ! JAVA_HOME="$(/usr/libexec/java_home -v 17+ 2>/dev/null)"; then die "no Java 17+ on the runner"; fi
export JAVA_HOME
maestro --version

# ---- 5. pick runtime and device from what the runner really has ----------------------------------------
PICK="$(xcrun simctl list -j | python3 -I -c '
import json, sys
d = json.load(sys.stdin)
def ver(r):
    return tuple(int(x) for x in r.get("version", "0").split(".") if x.isdigit())
runtimes = [r for r in d["runtimes"] if r.get("isAvailable") and r.get("platform", "iOS") == "iOS"]
runtimes.sort(key=ver, reverse=True)
wanted = ["com.apple.CoreSimulator.SimDeviceType.iPhone-17-Pro-Max", "com.apple.CoreSimulator.SimDeviceType.iPhone-16-Pro-Max"]
for dev in wanted:
    for r in runtimes:
        ids = [t["identifier"] for t in r.get("supportedDeviceTypes", [])]
        if dev in ids:
            print(r["identifier"], r["name"], dev)
            sys.exit(0)
sys.exit(1)
')" || die "no available iOS runtime with an iPhone 17 or 16 Pro Max device type"
RUNTIME_ID="$(echo "$PICK" | awk '{print $1}')"
RUNTIME_NAME="$(echo "$PICK" | awk '{print $2 " " $3}')"
DEVICE_TYPE_ID="$(echo "$PICK" | awk '{print $NF}')"
log "runtime $RUNTIME_ID ($RUNTIME_NAME), device type $DEVICE_TYPE_ID"

# ---- 6. simulator ---------------------------------------------------------------------------------------
UDID="$(xcrun simctl create "liveitup-capture-$$" "$DEVICE_TYPE_ID" "$RUNTIME_ID")" || die "simctl create failed"
log "simulator $UDID"
xcrun simctl boot "$UDID" || die "simctl boot failed"
SIM_STARTED=1
xcrun simctl bootstatus "$UDID" -b || die "simctl bootstatus failed"
xcrun simctl ui "$UDID" appearance light
xcrun simctl status_bar "$UDID" override --time 9:41 --batteryState charged --batteryLevel 100 --wifiBars 3 --cellularBars 4
xcrun simctl install "$UDID" "$APP_PATH" || die "simctl install failed"
# Reset every permission so the first-run state is the same on every run (PLAN-v2 item 3). A failure stops the run.
xcrun simctl privacy "$UDID" reset all "$BUNDLE_ID" || die "simctl privacy reset all failed (see the line above)"

# ---- 7. launch (one launch per run) ---------------------------------------------------------------------
log "launching $BUNDLE_ID, language $IN_LANG, locale $LOCALE"
xcrun simctl launch "$UDID" "$BUNDLE_ID" -AppleLanguages "($IN_LANG)" -AppleLocale "$LOCALE" || die "simctl launch failed"

mkdir -p "$WORK_DIR/maestro-debug"
MAESTRO_COMMON=(--device "$UDID")

shot() { xcrun simctl io "$UDID" screenshot --type=png "$1"; }

# ---- 8. flow --------------------------------------------------------------------------------------------
if [ "$IN_FLOW" = "discover" ]; then
  # Read-only: no taps. Dump what the app exposes so the pilot flow can be written against facts.
  log "discover: waiting 25 s, then hierarchy and screenshot"
  sleep 25
  shot "$OUT_DIR/discover-launch.png"
  if maestro "${MAESTRO_COMMON[@]}" hierarchy > "$OUT_DIR/hierarchy.json" 2> "$OUT_DIR/hierarchy.err"; then
    log "hierarchy dumped ($(wc -c < "$OUT_DIR/hierarchy.json") bytes)"
  else
    log "maestro hierarchy failed (see hierarchy.err); falling back to the no-tap discover flow"
    maestro "${MAESTRO_COMMON[@]}" test --debug-output "$WORK_DIR/maestro-debug" "$FLOW_FILE" || log "discover flow failed"
  fi
  FLOW_DONE="discover"
else
  log "running flow $IN_FLOW"
  maestro "${MAESTRO_COMMON[@]}" test --debug-output "$WORK_DIR/maestro-debug" "$FLOW_FILE" || die "maestro flow $IN_FLOW failed"
  FLOW_DONE="$IN_FLOW"
  sleep 2
  shot "$OUT_DIR/home-light-iphone69-en.png"
  # simctl writes frames only when the screen changes (a still screen gave a 0.067 s file, run 47462222085),
  # so the recording carries one slow read-only scroll down and back up; no tap.
  log "recording with a read-only scroll"
  xcrun simctl io "$UDID" recordVideo --codec=h264 --force "$OUT_DIR/home-light-iphone69-en.mov" &
  REC_PID=$!
  REC_T0=$(date +%s)
  sleep 1
  maestro "${MAESTRO_COMMON[@]}" test "$SCRIPT_DIR/flows/_rec-scroll-down.yaml" || log "scroll down failed"
  sleep 2
  maestro "${MAESTRO_COMMON[@]}" test "$SCRIPT_DIR/flows/_rec-scroll-up.yaml" || log "scroll up failed"
  REC_LEFT=$(( 11 - ($(date +%s) - REC_T0) ))
  [ "$REC_LEFT" -gt 0 ] && sleep "$REC_LEFT"
  kill -INT "$REC_PID" 2>/dev/null || true
  wait "$REC_PID" 2>/dev/null || true
  [ -s "$OUT_DIR/home-light-iphone69-en.mov" ] || die "recording is empty"
fi
log "done: $FLOW_DONE"
