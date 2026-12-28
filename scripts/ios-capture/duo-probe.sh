# The iPhone Duo probe, flows duo-a and duo-b. SOURCED by run-capture.sh (never run alone): it uses its UDID, run_flow,
# collect_media, need_time, log, die and folders. Written for bash 3.2.
# Every screen is walked on the CLOSED phone (Maestro cannot tap on the open display), then pictured closed, open landscape and open
# portrait, then the phone is closed again. A sheet or a scroll place that does not survive the fold is a finding, not a fault of the run.
# A failed flow, fold or picture is recorded and the probe goes on; the run ends red when anything is in the list.
# env: IN_HINGE_DIR = a checkout of github.com/artemnovichkov/hinge at the pinned commit (the workflow fetches and checks it).

HINGE="${IN_HINGE_DIR:?IN_HINGE_DIR is required}/skills/hinge/scripts/hinge"
[ -f "$HINGE" ] || die "the fold helper is not at $HINGE"
DUO_DIR="$OUT_DIR/duo"
mkdir -p "$DUO_DIR"
: > "$DUO_DIR/problems.txt"

duo_hinge() { bash "$HINGE" -d "$UDID" "$@"; }
duo_problem() { log "PROBLEM: $*"; echo "$*" >> "$DUO_DIR/problems.txt"; }

# duo_shot <screen> <pose>: the lit display, refused when black or of another size (one retry), then the posture and the hierarchy.
duo_shot() {
  local screen="$1" pose="$2" file try
  file="$SHOTS_DIR/$screen-$pose.png"
  for try in 1 2; do
    if duo_hinge screenshot "$file" && python3 -I "$TOOLS/duo_check.py" picture "$file" "$pose"; then break; fi
    if [ "$try" = "2" ]; then
      [ -f "$file" ] && mv "$file" "$DUO_DIR/refused-$screen-$pose.png"
      duo_problem "$screen $pose: no usable picture"
    else
      sleep 10
    fi
  done
  duo_hinge posture --json > "$DUO_DIR/$screen-$pose.posture.json" 2>&1 || log "$screen $pose: posture could not be read"
  run_limited "hierarchy" maestro "${MAESTRO_COMMON[@]}" hierarchy > "$DUO_DIR/$screen-$pose.hierarchy.json" 2> "$DUO_DIR/$screen-$pose.hierarchy.err" \
    || log "$screen $pose: hierarchy dump failed (see the .err file)"
}

duo_open() {
  duo_hinge open --wait && return 0
  log "the fold did not open: closing and trying once more"
  duo_hinge close --wait || true
  sleep 5
  duo_hinge open --wait
}

# A simulator that stops following the hinge needs a new boot; the app's data survives it.
duo_reboot() {
  log "restarting the simulator"
  xcrun simctl shutdown "$UDID" || true
  xcrun simctl boot "$UDID" && xcrun simctl bootstatus "$UDID" -b || die "the simulator did not come back"
  xcrun simctl launch "$UDID" "$BUNDLE_ID" -AppleLanguages "($IN_LANG)" -AppleLocale "$LOCALE" || die "the app did not start again"
  sleep 10
  duo_hinge close --wait || duo_problem "the phone is still not closed after the restart"
}

# duo_flow <name>: walk on the closed phone. No pictures.
duo_flow() {
  local name="$1" rc=0
  need_time 150 "step $name"
  log "step $name"
  run_flow "$name" "$SCRIPT_DIR/flows/duo/$name.yaml" || rc=$?
  collect_media "$name"
  [ "$rc" = "0" ] || duo_problem "$name: the flow failed (exit $rc); the pictures show the screen it stopped on"
}

# duo_screen <name>: walk, then the three pictures with one opening.
duo_screen() {
  local name="$1"
  duo_flow "$name"
  need_time 150 "the pictures of $name"
  duo_shot "$name" closed
  if duo_open; then
    sleep 4
    duo_shot "$name" open-landscape
    if duo_hinge orient landscape-left; then
      sleep 4
      duo_shot "$name" open-portrait
    else
      duo_problem "$name: the open phone did not turn"
    fi
    duo_hinge orient portrait || duo_problem "$name: the phone did not turn back"
  else
    duo_problem "$name: the phone did not open"
  fi
  if ! duo_hinge close --wait; then
    duo_problem "$name: the phone did not close"
    duo_reboot
  fi
  sleep 3
}

duo_hinge build-helper || die "the fold helper did not build"
duo_hinge close --wait || log "close before the first screen was not confirmed (a fresh simulator can ignore it)"

if [ "$IN_FLOW" = "duo-a" ]; then
  duo_screen a1-settings
  duo_screen a2-home
  duo_screen a3-plan-sheet
  duo_screen a4-favourites
  duo_screen a5-myshows
else
  duo_flow b0-setup
  duo_screen b1-artist
  duo_screen b2-show
  duo_screen b3-breakdown
  duo_screen b4-myshows
  duo_screen b5-favourites
fi

python3 -I "$TOOLS/duo_check.py" strips "$DUO_DIR" > "$DUO_DIR/strips.txt" 2>&1 || duo_problem "no hierarchy could be read: strips.txt is empty of findings"
cat "$DUO_DIR/strips.txt"
log "pictures: $(find "$SHOTS_DIR" -maxdepth 1 -name '*.png' | wc -l | tr -d ' ') of 15"
if [ -s "$DUO_DIR/problems.txt" ]; then
  die "$(wc -l < "$DUO_DIR/problems.txt" | tr -d ' ') problem(s), see duo/problems.txt"
fi
FLOW_DONE="$IN_FLOW"
