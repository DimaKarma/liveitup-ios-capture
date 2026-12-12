#!/usr/bin/env bash
# Live it UP: drive a prebuilt iOS SIMULATOR build on a macOS runner and collect raw captures.
# Called by .github/workflows/ios-sim-capture.yml. Inputs arrive ONLY as environment variables (IN_*),
# are validated here, and are never interpolated into shell text by the workflow.
# Rules and rollback: scripts/ios-capture/README.md. Production effects of each mode: RUN-EFFECTS.md.
# Written for bash 3.2 (the macOS system bash): no associative arrays, no mapfile, no empty-array expansion under set -u.
set -euo pipefail

# ---- pinned tooling -------------------------------------------------------------------------------------
# Maestro cli-2.13.0 (latest stable release read from the GitHub API on 2026-12-05). The asset digest
# published by GitHub and the checksums_sha256.txt of the same release agree on this value.
MAESTRO_VERSION="2.13.0"
MAESTRO_URL="https://github.com/mobile-dev-inc/maestro/releases/download/cli-${MAESTRO_VERSION}/maestro.zip"
MAESTRO_SHA256="ccc536679ed35e3a84b7e9e5c364f2371204c291fb331fec8c00e3e496dda5ff"

BUNDLE_ID="events.liveitup.app"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TOOLS="$SCRIPT_DIR/tools"

OUT_DIR="${OUT_DIR:?OUT_DIR is required}"
WORK_DIR="${WORK_DIR:?WORK_DIR is required}"
SHOTS_DIR="$OUT_DIR/shots"
VIDEOS_DIR="$OUT_DIR/videos"
mkdir -p "$OUT_DIR" "$WORK_DIR" "$OUT_DIR/diagnostics" "$SHOTS_DIR" "$VIDEOS_DIR"
exec > >(tee -a "$OUT_DIR/run.log") 2>&1

# ---- the deadline (audit F8) ---------------------------------------------------------------------------
# The job has timeout-minutes 40 (2400 s). A job killed by that timeout can lose its upload, so the script stops ITSELF earlier:
# it will not start a group that cannot finish, and it stops a running Maestro when only 45 s are left. DEADLINE_SECS counts from here.
START_EPOCH="$(date +%s)"
DEADLINE_SECS="${DEADLINE_SECS:-2100}"
[[ "$DEADLINE_SECS" =~ ^[0-9]+$ ]] || { echo "DEADLINE_SECS must be a number" >&2; exit 1; }
STARTED_UTC="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
UDID=""
SIM_STARTED=0
FLOW_DONE=""
FAIL_REASON=""
HWKB="not attempted"
BREW_PID=""
RUNTIME_NAME=""
DEVICE_TYPE_ID=""
LOCALE=""
FACT_SHOOT_DAY=""
FACT_RELEASE_DAY=""
FACT_MARGIN_DAYS=""
FACT_EVENT_ID=""
FACT_ARTIST_NAME=""
FACT_CITY=""
FACT_PLAN_FROM_DAY=""
FACT_PLAN_TO_DAY=""
FACT_SEARCH_Q=""

now_utc() { date -u +%Y-%m-%dT%H:%M:%SZ; }
elapsed() { echo $(( $(date +%s) - START_EPOCH )); }
remaining() { echo $(( DEADLINE_SECS - $(elapsed) )); }
log() { echo "[$(now_utc)] $*"; }
die() { FAIL_REASON="$*"; echo "FAIL: $*" >&2; exit 1; }

# need_time <seconds> <what>: refuse to start a step that cannot finish inside the deadline.
need_time() {
  local left
  left="$(remaining)"
  [ "$left" -ge "$1" ] || die "deadline: $left s left, $2 needs about $1 s"
}

# run_limited <label> <command...>: run in the background, poll, and stop it when 45 s are left. Returns the command's status, 124 on a stop.
run_limited() {
  local label="$1" pid rc
  shift
  "$@" &
  pid=$!
  while kill -0 "$pid" 2> /dev/null; do
    if [ "$(remaining)" -le 45 ]; then
      log "deadline reached during $label: stopping it"
      kill -TERM "$pid" 2> /dev/null || true
      sleep 5
      kill -KILL "$pid" 2> /dev/null || true
      wait "$pid" 2> /dev/null || true
      FAIL_REASON="deadline reached during $label"
      return 124
    fi
    sleep 3
  done
  rc=0
  wait "$pid" || rc=$?
  return "$rc"
}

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
  [ -n "$BREW_PID" ] && kill "$BREW_PID" > /dev/null 2>&1
  write_manifest "$rc"
  ( cd "$OUT_DIR" && find . -type f ! -name SHA256SUMS ! -name run.log -print0 | sort -z | xargs -0 shasum -a 256 > SHA256SUMS )
  return 0
}
trap collect_diagnostics EXIT

write_manifest() {
  # run.log keeps growing after this point, so it is listed by name only and left out of the hashes.
  M_RC="$1" M_REASON="$FAIL_REASON" M_STARTED="$STARTED_UTC" M_ENDED="$(now_utc)" M_UDID="$UDID" M_OUT="$OUT_DIR" \
  M_FLOW="${IN_FLOW:-}" M_LADDER_MAX="${IN_LADDER_MAX:-}" M_LANG="${IN_LANG:-}" M_LOCALE="$LOCALE" M_DEVICE="${IN_DEVICE:-}" \
  M_VERSION="${IN_EXPECT_VERSION:-}" M_ART_SHA="${IN_ARTIFACT_SHA256:-}" M_RUNTIME="$RUNTIME_NAME" M_DEVTYPE="$DEVICE_TYPE_ID" \
  M_MAESTRO="$MAESTRO_VERSION" M_ALLOW_EFFECTS="${IN_ALLOW_EFFECTS:-}" M_HWKB="$HWKB" M_DEADLINE_SECS="$DEADLINE_SECS" M_ELAPSED="$(elapsed)" \
  M_FACT_EVENT_ID="$FACT_EVENT_ID" M_FACT_ARTIST_NAME="$FACT_ARTIST_NAME" M_FACT_CITY="$FACT_CITY" M_FACT_PLAN_FROM_DAY="$FACT_PLAN_FROM_DAY" \
  M_FACT_PLAN_TO_DAY="$FACT_PLAN_TO_DAY" M_FACT_SEARCH_Q="$FACT_SEARCH_Q" M_FACT_SHOOT_DAY="$FACT_SHOOT_DAY" M_FACT_RELEASE_DAY="$FACT_RELEASE_DAY" \
  M_FACT_MARGIN_DAYS="$FACT_MARGIN_DAYS" \
  python3 -I "$TOOLS/write_manifest.py" || echo "manifest could not be written" >&2
}

# ---- 1. validate inputs ---------------------------------------------------------------------------------
log "validating inputs"
URL="${IN_ARTIFACT_URL:-}"
SHA="${IN_ARTIFACT_SHA256:-}"
[[ "$URL" =~ ^https://expo\.dev/artifacts/eas/[A-Za-z0-9._-]+\.tar\.gz$ ]] || die "secret IOS_SIM_ARTIFACT_URL is missing or does not match https://expo.dev/artifacts/eas/<name>.tar.gz"
[[ "$SHA" =~ ^[0-9a-f]{64}$ ]] || die "artifact_sha256 must be 64 lowercase hex characters"
[[ "${IN_EXPECT_VERSION:-}" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "expect_version must look like 1.5.2"
case "${IN_DEVICE:-}" in iphone-69 | ipad-13) ;; *) die "device not in allowlist: iphone-69 ipad-13" ;; esac
case "${IN_LANG:-}" in en | es | fr | de) ;; *) die "lang not in allowlist: en es fr de (fr-CA ships from the fr captures)" ;; esac
case "${IN_FLOW:-}" in discover | 00-pilot-city-home | discover-ladder | full-frames | full-video | site-pairs | tour-check | grain-pairs) ;; *) die "flow not in allowlist: discover 00-pilot-city-home discover-ladder full-frames full-video site-pairs tour-check grain-pairs" ;; esac
IN_GRAIN="${IN_GRAIN:-base}"
case "$IN_GRAIN" in base | A | B | C | pick) ;; *) die "grain not in allowlist: base A B C pick" ;; esac
# grain-pairs (job grain-stronger-1212): home, search list and one show, light and dark, no production effect (no artist-events call).
if [ "$IN_FLOW" = "grain-pairs" ] && { [ "$IN_LANG" != "en" ] || [ "$IN_DEVICE" != "iphone-69" ]; }; then
  die "flow grain-pairs runs with device=iphone-69 and lang=en only"
fi
IN_LADDER_MAX="${IN_LADDER_MAX:-4}"
[[ "$IN_LADDER_MAX" =~ ^[1-8]$ ]] || die "ladder_max must be a digit from 1 to 8"
IN_ALLOW_EFFECTS="${IN_ALLOW_EFFECTS:-false}"
case "$IN_ALLOW_EFFECTS" in true | false) ;; *) die "allow_effects must be true or false" ;; esac
# The pilot flow taps English strings and one iPhone position, so it runs on the iPhone in English only.
if [ "$IN_FLOW" = "00-pilot-city-home" ] && { [ "$IN_LANG" != "en" ] || [ "$IN_DEVICE" != "iphone-69" ]; }; then
  die "flow 00-pilot-city-home runs with device=iphone-69 and lang=en only"
fi
if [ "$IN_FLOW" = "tour-check" ] && { [ "$IN_LANG" != "en" ] || [ "$IN_DEVICE" != "ipad-13" ]; }; then
  die "flow tour-check runs with device=ipad-13 and lang=en only"
fi
# The website pairs (site-screens-reshoot-1206) are English iPhone frames only: the site serves one image set for every language, and the
# c9 footnote anchor is the English text.
if [ "$IN_FLOW" = "site-pairs" ] && { [ "$IN_LANG" != "en" ] || [ "$IN_DEVICE" != "iphone-69" ]; }; then
  die "flow site-pairs runs with device=iphone-69 and lang=en only"
fi
# Language and region are separate (audit F5): the region is US in every run so the app's currency is USD. The simulator's own system
# language stays English, so the system 'Open in Live it UP?' dialog says 'Open'.
case "$IN_LANG" in
  en) LOCALE="en_US" ;;
  es) LOCALE="es_US" ;;
  fr) LOCALE="fr_US" ;;
  de) LOCALE="de_US" ;; # German app language, US region: USD and miles like every store set (de-DE store page, job store-shots-de-160)
esac
case "$IN_DEVICE" in
  iphone-69) PLAN_PRESET=0 ;;
  ipad-13) PLAN_PRESET=1 ;; # the plan is set before the chain on iPad (flows/g1b-plan-first.yaml)
esac

# Does this run touch production beyond a reader's Home load? (RUN-EFFECTS.md) Then it needs the written switch AND today's shoot-day facts.
EFFECT_RUN=0
case "$IN_FLOW" in
  full-frames | full-video | site-pairs) EFFECT_RUN=1 ;;
  discover-ladder) if [ "$IN_LADDER_MAX" -ge 5 ]; then EFFECT_RUN=1; fi ;;
esac
FACTS_MODE=""
if [ "$EFFECT_RUN" = "1" ]; then
  WHAT="flow $IN_FLOW"
  if [ "$IN_FLOW" = "discover-ladder" ]; then WHAT="flow $IN_FLOW up to rung $IN_LADDER_MAX"; fi
  [ "$IN_ALLOW_EFFECTS" = "true" ] || die "$WHAT calls the artist-events endpoint: set allow_effects=true (RUN-EFFECTS.md)"
  FACTS_MODE="--live"
fi
FACT_ARGS=()
FACTS_OUT="$(python3 -I "$TOOLS/check_facts.py" "$SCRIPT_DIR/facts.env" "$SCRIPT_DIR/sql" $FACTS_MODE --emit)" || { echo "$FACTS_OUT"; die "facts.env check failed (see above)"; }
echo "$FACTS_OUT" | grep -v '^FACT ' || true
while IFS= read -r line; do
  case "$line" in
    "FACT "*)
      kv="${line#FACT }"
      key="${kv%%=*}"
      val="${kv#*=}"
      [[ "$key" =~ ^[A-Z_]+$ ]] || die "bad fact key"
      printf -v "FACT_$key" '%s' "$val"
      case "$key" in
        SHOOT_DAY | RELEASE_DAY | MARGIN_DAYS) ;;
        *) FACT_ARGS+=(-e "$kv") ;;
      esac
      ;;
  esac
done <<< "$FACTS_OUT"
[ "${#FACT_ARGS[@]}" -eq 16 ] || die "facts.env gave $(( ${#FACT_ARGS[@]} / 2 )) values, expected 8"

STR_ARGS=()
STR_OUT="$(python3 -I "$TOOLS/strings_args.py" "$SCRIPT_DIR/strings" "$IN_LANG")" || die "strings for $IN_LANG could not be read"
while IFS= read -r line; do
  STR_ARGS+=(-e "$line")
done <<< "$STR_OUT"
log "facts: ${#FACT_ARGS[@]} values; strings: ${#STR_ARGS[@]} names for $IN_LANG; mode $IN_FLOW; effects run: $EFFECT_RUN"

# ---- 2. environment facts -------------------------------------------------------------------------------
log "runner: $(sw_vers -productName) $(sw_vers -productVersion), arch $(uname -m)"
xcodebuild -version
xcrun simctl list runtimes
xcrun simctl list devicetypes | grep -i "iPhone 1[67] Pro Max\|iPad Pro 13" || true
java -version 2>&1 || true

# The OCR pass needs tesseract; installing it takes a minute, so it runs in the background while the simulator works (full modes only).
case "$IN_FLOW" in
  full-frames | full-video | site-pairs)
    log "installing tesseract in the background"
    ( HOMEBREW_NO_AUTO_UPDATE=1 HOMEBREW_NO_INSTALL_CLEANUP=1 HOMEBREW_NO_ENV_HINTS=1 brew install tesseract > "$OUT_DIR/diagnostics/brew-tesseract.log" 2>&1 ) &
    BREW_PID=$!
    ;;
esac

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

# Paper grain (job grain-stronger-1212): the six PNGs inside the app, listed for every run; for A, B, C they are replaced by the variant files.
GRAIN_DST="$APP_PATH/assets/assets/grain"
GRAIN_FILES=(paper-ink paper-ink@2x paper-ink@3x paper-light paper-light@2x paper-light@3x)
mkdir -p "$OUT_DIR/diagnostics"
{ echo "grain variant: $IN_GRAIN"; find "$APP_PATH" -iname 'paper-*' | sort; } > "$OUT_DIR/diagnostics/grain-find.txt" 2>&1
if [ "$IN_GRAIN" != "base" ]; then
  GRAIN_SRC="$SCRIPT_DIR/grain-variants/$IN_GRAIN"
  for f in "${GRAIN_FILES[@]}"; do
    [ -f "$GRAIN_DST/$f.png" ] || die "grain: $f.png is not inside the app at assets/assets/grain (see diagnostics/grain-find.txt)"
    [ -s "$GRAIN_SRC/$f.png" ] || die "grain: variant file $GRAIN_SRC/$f.png is missing"
  done
  for f in "${GRAIN_FILES[@]}"; do cp "$GRAIN_SRC/$f.png" "$GRAIN_DST/$f.png" || die "grain: copy of $f.png failed"; done
  codesign --force --sign - "$APP_PATH" > "$OUT_DIR/diagnostics/grain-codesign.txt" 2>&1 || log "grain: ad-hoc codesign returned non-zero (see diagnostics/grain-codesign.txt); continuing"
fi
if [ -d "$GRAIN_DST" ]; then ( cd "$GRAIN_DST" && shasum -a 256 *.png ) > "$OUT_DIR/diagnostics/grain-sha256.txt" 2>&1; fi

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
if ! JAVA_HOME="$(/usr/libexec/java_home -v 17+ 2> /dev/null)"; then die "no Java 17+ on the runner"; fi
export JAVA_HOME
maestro --version

# ---- 5. pick runtime and device from what the runner really has ----------------------------------------
PICK="$(xcrun simctl list -j | python3 -I "$TOOLS/pick_device.py" "$IN_DEVICE")" || die "no available iOS runtime with a device type for $IN_DEVICE"
IFS=$'\t' read -r RUNTIME_ID RUNTIME_LABEL DEVICE_TYPE_ID DEVICE_TYPE_NAME <<< "$PICK"
RUNTIME_NAME="$RUNTIME_LABEL $DEVICE_TYPE_NAME"
log "runtime $RUNTIME_ID ($RUNTIME_LABEL), device type $DEVICE_TYPE_ID ($DEVICE_TYPE_NAME)"

# ---- 6. simulator ---------------------------------------------------------------------------------------
# Hardware keyboard (audit F9): ask the Simulator preference for a connected hardware keyboard so no soft keyboard covers the frames.
# UNVERIFIED on a headless runner (no Simulator.app window): the ladder's rung 4 dump counts keyboard elements and says whether it worked.
if defaults write com.apple.iphonesimulator ConnectHardwareKeyboard -bool true 2> /dev/null; then
  HWKB="ConnectHardwareKeyboard=$(defaults read com.apple.iphonesimulator ConnectHardwareKeyboard 2> /dev/null || echo unreadable); effect proven only by the ladder keyboard probe"
else
  HWKB="defaults write failed"
fi
log "hardware keyboard step: $HWKB"
UDID="$(xcrun simctl create "liveitup-capture-$$" "$DEVICE_TYPE_ID" "$RUNTIME_ID")" || die "simctl create failed"
log "simulator $UDID"
xcrun simctl boot "$UDID" || die "simctl boot failed"
SIM_STARTED=1
xcrun simctl bootstatus "$UDID" -b || die "simctl bootstatus failed"
xcrun simctl ui "$UDID" appearance light
xcrun simctl status_bar "$UDID" override --time 9:41 --batteryState charged --batteryLevel 100 --cellularMode active --cellularBars 4 --wifiBars 3
xcrun simctl install "$UDID" "$APP_PATH" || die "simctl install failed"
# Reset every permission so the first-run state is the same on every run (PLAN-v2 item 3). A failure stops the run.
xcrun simctl privacy "$UDID" reset all "$BUNDLE_ID" || die "simctl privacy reset all failed (see the line above)"

# ---- 7. launch (one launch per run) ---------------------------------------------------------------------
log "launching $BUNDLE_ID, language $IN_LANG, locale $LOCALE"
xcrun simctl launch "$UDID" "$BUNDLE_ID" -AppleLanguages "($IN_LANG)" -AppleLocale "$LOCALE" || die "simctl launch failed"

mkdir -p "$WORK_DIR/maestro-debug" "$WORK_DIR/maestro-out"
MAESTRO_COMMON=(--device "$UDID")
# Everything a flow reads arrives as -e NAME=VALUE: the device, the language, the folders, the facts and the strings of the language.
ENV_ARGS=(-e "DEVICE=$IN_DEVICE" -e "LANG_CODE=$IN_LANG" -e "SHOTS=$SHOTS_DIR" -e "VIDEOS=$VIDEOS_DIR" -e "PLAN_PRESET=$PLAN_PRESET")
ENV_ARGS+=("${FACT_ARGS[@]}")
ENV_ARGS+=("${STR_ARGS[@]}")

shot() { xcrun simctl io "$UDID" screenshot --type=png "$1"; }

# run_flow <name> <flow file>: one Maestro invocation (one driver start, ~20 s), debug output per name. Stops itself at the deadline.
run_flow() {
  local name="$1" flow="$2"
  mkdir -p "$WORK_DIR/maestro-debug/$name" "$WORK_DIR/maestro-out/$name"
  run_limited "$name" maestro "${MAESTRO_COMMON[@]}" test "${ENV_ARGS[@]}" \
    --debug-output "$WORK_DIR/maestro-debug/$name" --test-output-dir "$WORK_DIR/maestro-out/$name" "$flow"
}

# collect_media <name>: takeScreenshot and startRecording are asked to write under SHOTS and VIDEOS; whatever Maestro put in its own
# output folder or the working directory under a scenario file name is moved there too (OPEN.md Q3). Maestro's own failure screenshots
# keep their own place (diagnostics).
collect_media() {
  local name="$1" dir f b
  for dir in "$WORK_DIR/maestro-out/$name" "$WORK_DIR/maestro-debug/$name" "$PWD"; do
    [ -d "$dir" ] || continue
    while IFS= read -r f; do
      b="$(basename "$f")"
      if [ ! -e "$SHOTS_DIR/$b" ]; then mv "$f" "$SHOTS_DIR/$b"; log "moved screenshot $b into shots/"; fi
    done < <(find "$dir" -maxdepth 4 -type f -name '[0-9][0-9]-c[0-9]-*.png' 2> /dev/null)
    while IFS= read -r f; do
      b="$(basename "$f")"
      if [ ! -e "$VIDEOS_DIR/$b" ]; then mv "$f" "$VIDEOS_DIR/$b"; log "moved recording $b into videos/"; fi
    done < <(find "$dir" -maxdepth 4 -type f \( -name 'seg-[abc]-*.mov' -o -name 'seg-[abc]-*.mp4' -o -name 'probe.mov' -o -name 'probe.mp4' \) 2> /dev/null)
  done
}

# commands_files <name>: Maestro 2.13 writes commands.json into its artifacts folder (maestro-out/<name>/<timestamp>/), older builds wrote
# commands-*.json into --debug-output. The JSON files of both places are listed for marks_to_offsets.py and copied to diagnostics.
commands_files() {
  find "$WORK_DIR/maestro-out/$1" "$WORK_DIR/maestro-debug/$1" -type f \( -name 'commands.json' -o -name 'commands-*.json' \) 2> /dev/null | sort
}
save_maestro_json() {
  local name="$1" f rel
  while IFS= read -r f; do
    rel="${f#"$WORK_DIR"/}"
    mkdir -p "$OUT_DIR/diagnostics/maestro-json/$(dirname "$rel")"
    cp "$f" "$OUT_DIR/diagnostics/maestro-json/$rel"
  done < <(find "$WORK_DIR/maestro-out/$name" -type f \( -name 'commands.json' -o -name 'manifest.json' \) 2> /dev/null)
}

check_sizes() {
  python3 -I "$TOOLS/check_frames.py" --dir "$1" --device "$IN_DEVICE" --lang "$IN_LANG" --out "$WORK_DIR/sizes-$2.json" --sizes-only
}

# ---- 8. flow --------------------------------------------------------------------------------------------
case "$IN_FLOW" in
  discover)
    # Read-only: no taps. Dump what the app exposes so the flows can be checked against facts.
    FLOW_FILE="$SCRIPT_DIR/flows/discover.yaml"
    log "discover: waiting 25 s, then hierarchy and screenshot"
    sleep 25
    shot "$OUT_DIR/discover-launch.png"
    if maestro "${MAESTRO_COMMON[@]}" hierarchy > "$OUT_DIR/hierarchy.json" 2> "$OUT_DIR/hierarchy.err"; then
      log "hierarchy dumped ($(wc -c < "$OUT_DIR/hierarchy.json") bytes)"
    else
      log "maestro hierarchy failed (see hierarchy.err); falling back to the no-tap discover flow"
      maestro "${MAESTRO_COMMON[@]}" test --debug-output "$WORK_DIR/maestro-debug" "$FLOW_FILE" || log "discover flow failed"
    fi
    mkdir -p "$OUT_DIR/discover"
    cp "$OUT_DIR/discover-launch.png" "$OUT_DIR/discover/rung-0.png"
    check_sizes "$OUT_DIR/discover" discover || die "discover screenshot has the wrong size (see above)"
    FLOW_DONE="discover"
    ;;

  00-pilot-city-home)
    FLOW_FILE="$SCRIPT_DIR/flows/00-pilot-city-home.yaml"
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
    kill -INT "$REC_PID" 2> /dev/null || true
    wait "$REC_PID" 2> /dev/null || true
    [ -s "$OUT_DIR/home-light-iphone69-en.mov" ] || die "recording is empty"
    mkdir -p "$OUT_DIR/pilot-size"
    cp "$OUT_DIR/home-light-iphone69-en.png" "$OUT_DIR/pilot-size/pilot.png"
    check_sizes "$OUT_DIR/pilot-size" pilot || die "pilot screenshot has the wrong size (see above)"
    ;;

  discover-ladder)
    # The ladder (MATRIX.md): each rung is its own Maestro invocation, followed by a simctl screenshot and a hierarchy dump, so the first
    # runs settle what the flows assumed (labels, ids, back controls, the keyboard, recording) before any full run. Rungs 5 and up have
    # production effects (RUN-EFFECTS.md) and were gated above.
    LADDER_DIR="$OUT_DIR/ladder"
    mkdir -p "$LADDER_DIR"
    LADDER_FILES=("" r1-city r2-home r3-plan r4-search r5-chain r6-trip r7-save r8-favourites)
    LADDER_GROUP_SECS=75
    : > "$LADDER_DIR/report.txt"
    ladder_dump() { # <label>
      shot "$LADDER_DIR/$1.png"
      if maestro "${MAESTRO_COMMON[@]}" hierarchy > "$LADDER_DIR/$1.hierarchy.json" 2> "$LADDER_DIR/$1.hierarchy.err"; then
        local t n
        {
          echo "== $1 ($(wc -c < "$LADDER_DIR/$1.hierarchy.json") bytes of hierarchy)"
          for t in "Back to" "Go back" "Keyboard" '"space"' '"shift"' "ticket-bar-total" "plan-trip-button" "dates-chip" "day-2027" "home-pending" \
            "my-shows-save" "trip-sheet-close" "near-title" "Open in"; do
            n="$(grep -c -F -- "$t" "$LADDER_DIR/$1.hierarchy.json" || true)"
            echo "   $t: $n"
          done
        } >> "$LADDER_DIR/report.txt"
      else
        echo "== $1: hierarchy dump failed (see $1.hierarchy.err)" >> "$LADDER_DIR/report.txt"
      fi
    }
    ladder_dump rung-0
    rung=1
    while [ "$rung" -le "$IN_LADDER_MAX" ]; do
      need_time "$LADDER_GROUP_SECS" "ladder rung $rung"
      name="${LADDER_FILES[$rung]}"
      log "ladder rung $rung: $name"
      rung_rc=0
      run_flow "ladder-$name" "$SCRIPT_DIR/flows/ladder/$name.yaml" || rung_rc=$?
      collect_media "ladder-$name"
      save_maestro_json "ladder-$name"
      if [ "$rung_rc" != "0" ]; then
        ladder_dump "rung-$rung-failed"
        die "ladder rung $rung ($name) failed"
      fi
      ladder_dump "rung-$rung"
      if [ "$rung" = "2" ]; then
        # The recording probe (no production effect): does Maestro's startRecording work, where does the file land, do the MARK labels
        # reach the commands log? A failure here is a finding, not a stop.
        need_time "$LADDER_GROUP_SECS" "the recording probe"
        if run_flow "ladder-probe" "$SCRIPT_DIR/flows/ladder/rp-record-probe.yaml"; then
          collect_media "ladder-probe"
          ls -l "$VIDEOS_DIR" >> "$LADDER_DIR/report.txt" 2>&1 || true
          save_maestro_json ladder-probe
          if python3 -I "$TOOLS/marks_to_offsets.py" $(commands_files ladder-probe) --out "$LADDER_DIR/probe-offsets.json" >> "$LADDER_DIR/report.txt" 2>&1; then
            log "recording probe: offsets written"
          else
            log "recording probe: marks_to_offsets.py failed (see ladder/report.txt): the commands-file shape differs"
          fi
        else
          log "recording probe: the flow failed (see diagnostics): startRecording is not usable as written"
        fi
      fi
      rung=$((rung + 1))
    done
    check_sizes "$LADDER_DIR" ladder || die "a ladder screenshot has the wrong size (see above)"
    FLOW_DONE="discover-ladder $IN_LADDER_MAX"
    ;;

  site-pairs | grain-pairs)
    # Website frames (site-screens-reshoot-1206): every frame twice, LIGHT then DARK, the dark one seconds later on the same screen with
    # nothing tapped in between, so both carry the same figures. The light frame is taken by the flow; then the simulator appearance
    # goes to dark, site/shot-now.yaml takes '<name>-dark', and the appearance goes back to light before the next step.
    : > "$OUT_DIR/groups.tsv"
    site_step() { # site_step <name> <flow file> <seconds> [<light frame name> (empty = no dark twin)]
      local name="$1" flow="$2" secs="$3" light="${4:-}" s_start rc=0
      need_time "$secs" "site step $name"
      s_start="$(now_utc)"
      log "site step $name"
      run_flow "$name" "$flow" || rc=$?
      printf '%s\t%s\t%s\t%s\n' "$name" "$s_start" "$(now_utc)" "$rc" >> "$OUT_DIR/groups.tsv"
      collect_media "$name"
      if [ "$rc" != "0" ]; then
        maestro "${MAESTRO_COMMON[@]}" hierarchy > "$OUT_DIR/diagnostics/hierarchy-fail-$name.json" 2> /dev/null || true
        [ -n "$FAIL_REASON" ] || FAIL_REASON="maestro site step $name failed (exit $rc)"
        exit 1
      fi
      [ -n "$light" ] || return 0
      [ -s "$SHOTS_DIR/$light.png" ] || die "site step $name: the light frame $light.png is missing"
      xcrun simctl ui "$UDID" appearance dark || die "simctl appearance dark failed"
      sleep 3
      mkdir -p "$WORK_DIR/maestro-debug/$name-dark" "$WORK_DIR/maestro-out/$name-dark"
      rc=0
      run_limited "$name-dark" maestro "${MAESTRO_COMMON[@]}" test "${ENV_ARGS[@]}" -e "SHOT_NAME=$light-dark" \
        --debug-output "$WORK_DIR/maestro-debug/$name-dark" --test-output-dir "$WORK_DIR/maestro-out/$name-dark" "$SCRIPT_DIR/flows/site/shot-now.yaml" || rc=$?
      collect_media "$name-dark"
      xcrun simctl ui "$UDID" appearance light || die "simctl appearance light failed"
      sleep 3
      [ "$rc" = "0" ] || die "site step $name: the dark twin failed (exit $rc)"
      [ -s "$SHOTS_DIR/$light-dark.png" ] || die "site step $name: the dark frame $light-dark.png is missing"
      check_sizes "$SHOTS_DIR" "after-$name" || die "after site step $name: a screenshot is missing or has the wrong size"
    }
    site_step g1-setup "$SCRIPT_DIR/flows/g1-setup.yaml" 300
    if [ "$IN_FLOW" = "grain-pairs" ]; then
      # Home (un-planned, quiet), the 'oliver' search list, one show opened by deep link: the three backgrounds the grain sits under.
      site_step c1-home "$SCRIPT_DIR/flows/grain/home-shot.yaml" 150 "01-c1-grain-home-$IN_LANG"
      site_step c7 "$SCRIPT_DIR/flows/site/s7-search-keep.yaml" 150 "07-c7-search-$FACT_SEARCH_Q-$IN_LANG"
      site_step c7-clear "$SCRIPT_DIR/flows/site/s7-clear.yaml" 60
      site_step c2-show "$SCRIPT_DIR/flows/grain/show-shot.yaml" 240 "02-c2-grain-show-$IN_LANG"
      FLOW_DONE="$IN_FLOW"
    else
    site_step c1 "$SCRIPT_DIR/flows/c1-lakeview-artist.yaml" 200 "01-c1-lakeview-artist-$IN_LANG"
    site_step c2 "$SCRIPT_DIR/flows/c2-lakeview-total.yaml" 150 "02-c2-lakeview-total-$IN_LANG"
    site_step c3 "$SCRIPT_DIR/flows/c3-lakeview-saved.yaml" 150 "03-c3-lakeview-saved-$IN_LANG"
    site_step c7 "$SCRIPT_DIR/flows/site/s7-search-keep.yaml" 150 "07-c7-search-$FACT_SEARCH_Q-$IN_LANG"
    site_step c7-clear "$SCRIPT_DIR/flows/site/s7-clear.yaml" 60
    site_step c9 "$SCRIPT_DIR/flows/site/c9-tba-event.yaml" 200 "09-c9-tba-event-$IN_LANG"
    FLOW_DONE="$IN_FLOW"
    fi
    if [ -n "$BREW_PID" ]; then
      if wait "$BREW_PID"; then log "tesseract installed"; else log "tesseract install failed (see diagnostics/brew-tesseract.log)"; fi
      BREW_PID=""
    fi
    if [ "$IN_FLOW" = "site-pairs" ]; then
    need_time 90 "the frame check"
    python3 -I "$TOOLS/check_frames.py" --dir "$SHOTS_DIR" --device "$IN_DEVICE" --lang "$IN_LANG" \
      --release-day "$FACT_RELEASE_DAY" --shoot-day "$FACT_SHOOT_DAY" --margin "$FACT_MARGIN_DAYS" --out "$OUT_DIR/frames-report.json" \
      --frames c1,c2,c3,c7,c9 || die "frame check failed: sizes, dates or text (see frames-report.json and ocr/)"
    fi
    ;;

  tour-check)
    # Release 1.6.1 first-run tour check on the iPad (C11). Four checks in one run, three Maestro invocations, two app starts:
    #   t1 (the launch above, fresh install): (a) the tour on the split Home, (b) rotation with it open, Done.
    #   kill + launch again, t2: (c) no tour.
    #   uninstall, install, reset, launch (fresh install again), t3: (d) no tour while a show is pushed; control: Home shows it.
    # No production effect beyond Home and show-page reads (no artist-events call). Frames are evidence (c0), landscape ones are 2752x2064.
    tour_step() { # tour_step <name> <flow file> <seconds>
      local name="$1" flow="$2" secs="$3" s_start rc=0
      need_time "$secs" "tour step $name"
      s_start="$(now_utc)"
      log "tour step $name"
      run_flow "$name" "$flow" || rc=$?
      printf '%s\t%s\t%s\t%s\n' "$name" "$s_start" "$(now_utc)" "$rc" >> "$OUT_DIR/groups.tsv"
      collect_media "$name"
      save_maestro_json "$name"
      xcrun simctl io "$UDID" screenshot --type=png "$OUT_DIR/diagnostics/after-$name.png" > /dev/null 2>&1 || true
      if [ "$rc" != "0" ]; then
        maestro "${MAESTRO_COMMON[@]}" hierarchy > "$OUT_DIR/diagnostics/hierarchy-fail-$name.json" 2> /dev/null || true
        [ -n "$FAIL_REASON" ] || FAIL_REASON="maestro tour step $name failed (exit $rc)"
        exit 1
      fi
    }
    : > "$OUT_DIR/groups.tsv"
    tour_step t1-tour-first-run "$SCRIPT_DIR/flows/t1-tour-first-run.yaml" 420
    # (c) a real kill and a new launch (state persisted by the app)
    xcrun simctl terminate "$UDID" "$BUNDLE_ID" || log "terminate: app was not running"
    sleep 3
    xcrun simctl launch "$UDID" "$BUNDLE_ID" -AppleLanguages "($IN_LANG)" -AppleLocale "$LOCALE" || die "simctl relaunch failed"
    tour_step t2-tour-relaunch "$SCRIPT_DIR/flows/t2-tour-relaunch.yaml" 240
    # (d) a fresh install again: the tour is pending again
    xcrun simctl terminate "$UDID" "$BUNDLE_ID" || log "terminate: app was not running"
    xcrun simctl uninstall "$UDID" "$BUNDLE_ID" || die "simctl uninstall failed"
    xcrun simctl install "$UDID" "$APP_PATH" || die "simctl reinstall failed"
    xcrun simctl privacy "$UDID" reset all "$BUNDLE_ID" || die "simctl privacy reset all failed"
    xcrun simctl launch "$UDID" "$BUNDLE_ID" -AppleLanguages "($IN_LANG)" -AppleLocale "$LOCALE" || die "simctl launch (fresh) failed"
    tour_step t3-tour-show-pushed "$SCRIPT_DIR/flows/t3-tour-show-pushed.yaml" 420
    FLOW_DONE="$IN_FLOW"
    ;;

  full-frames | full-video)
    GROUP_FILES=("g1-setup")
    GROUP_SECS=("300")
    if [ "$IN_DEVICE" = "ipad-13" ]; then
      GROUP_FILES+=("g1b-plan-first")
      GROUP_SECS+=("200")
    fi
    if [ "$IN_FLOW" = "full-video" ]; then GROUP_FILES+=("g2-chain-video"); else GROUP_FILES+=("g2-chain-frames"); fi
    GROUP_SECS+=("420")
    GROUP_FILES+=("g3-tail")
    GROUP_SECS+=("540") # includes the OCR pass that follows (about 120 s)
    : > "$OUT_DIR/groups.tsv"
    i=0
    while [ "$i" -lt "${#GROUP_FILES[@]}" ]; do
      g="${GROUP_FILES[$i]}"
      need_time "${GROUP_SECS[$i]}" "group $g"
      g_start="$(now_utc)"
      log "group $g"
      rc=0
      run_flow "$g" "$SCRIPT_DIR/flows/$g.yaml" || rc=$?
      printf '%s\t%s\t%s\t%s\n' "$g" "$g_start" "$(now_utc)" "$rc" >> "$OUT_DIR/groups.tsv"
      collect_media "$g"
      if [ "$rc" != "0" ]; then
        # The app is still on the screen where the group stopped: keep its hierarchy (one read-only call, no tap).
        maestro "${MAESTRO_COMMON[@]}" hierarchy > "$OUT_DIR/diagnostics/hierarchy-fail-$g.json" 2> /dev/null || true
        [ -n "$FAIL_REASON" ] || FAIL_REASON="maestro group $g failed (exit $rc)"
        exit 1
      fi
      check_sizes "$SHOTS_DIR" "after-$g" || die "after group $g: a screenshot is missing or has the wrong size (see above)"
      i=$((i + 1))
    done
    FLOW_DONE="$IN_FLOW"
    if [ "$IN_FLOW" = "full-video" ]; then
      for seg in a b c; do
        found="$(find "$VIDEOS_DIR" -maxdepth 1 -type f -name "seg-$seg-$IN_LANG.*" | head -n 1)"
        [ -n "$found" ] && [ -s "$found" ] || die "recording seg-$seg-$IN_LANG is missing or empty in videos/"
        log "recording $(basename "$found"): $(stat -f%z "$found") bytes"
      done
      save_maestro_json g2-chain-video
      python3 -I "$TOOLS/marks_to_offsets.py" $(commands_files g2-chain-video) --out "$VIDEOS_DIR/offsets.json" \
        || die "marks_to_offsets.py failed: the MARK labels did not reach the commands log in the expected shape"
    fi
    # The OCR, date and text pass over every frame (audit F6, F7, F10). A job that cannot run it is red: absence of a complaint is not a pass.
    if [ -n "$BREW_PID" ]; then
      if wait "$BREW_PID"; then log "tesseract installed"; else log "tesseract install failed (see diagnostics/brew-tesseract.log)"; fi
      BREW_PID=""
    fi
    need_time 60 "the frame check"
    python3 -I "$TOOLS/check_frames.py" --dir "$SHOTS_DIR" --device "$IN_DEVICE" --lang "$IN_LANG" \
      --release-day "$FACT_RELEASE_DAY" --shoot-day "$FACT_SHOOT_DAY" --margin "$FACT_MARGIN_DAYS" --out "$OUT_DIR/frames-report.json" \
      || die "frame check failed: sizes, dates or text (see frames-report.json and ocr/)"
    ;;
esac
log "done: $FLOW_DONE (elapsed $(elapsed) s of $DEADLINE_SECS)"
