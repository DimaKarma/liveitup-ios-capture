# SCENARIO: store frames on the GitHub macOS simulator

Status: implemented as flows under `flows/`, NOT yet run end to end. Every selector is unverified until the discover ladder has run
(OPEN.md). This file is the design; the flows are the truth when they differ, and `tools/lint_flows.py` is the check.

## 1. What a run produces

| Device (`device` input) | Raw frame size (asserted) | Frames per language | Video segments per language |
|---|---|---|---|
| `iphone-69` iPhone 17 Pro Max, 6.9" portrait | 1320x2868 | 7 (c1 c2 c3 c5 c6 c7 c8) | 3 (v1 v2 v3) |
| `ipad-13` iPad Pro 13-inch (M4), portrait | 2064x2752 | 7 (same ids) | 3 (same ids) |

Languages: `en`, `es`, `fr`. Store locale fr-CA ships from the `fr` captures (the app's fr-CA overlay is 51 keys; whether any of them
changes a word on a frame is an open check, OPEN.md D3). es-ES and es-MX share `es`; fr-FR uses `fr`. de has no catalog and is not captured.
Card c4 (a notification state) is not producible on a simulator and is dropped.

## 2. Hard rules for every flow (enforced by `tools/lint_flows.py`)

1. A flow never launches, kills, resets or reinstalls the app. The runner script installs, resets privacy and launches once.
2. Never tapped: ticket, flight, stay and transfer controls, share, rate, alerts, "This Device", "Allow", "Add to calendar", merch, eSIM,
   reset and delete rows, follow and bell controls, "Turn on reminders". The lint holds the allowlist of tapped texts and ids and also
   resolves every tapped string through `strings/en.json` against the never-tap words.
3. A coordinate tap exists in exactly one place: `_lib/back.yaml` (position fallback at 8%,10%, used only after the "Back to .+" label failed) and
   the pilot. Swipes exist only in `_lib/nudge.yaml` and the pilot's recording files.
4. Typed text is limited to the city, the search query and the three star searches. `openLink` is limited to the show deep link.
5. Every frame passes `_lib/guard-clean.yaml` first: no "Update required" page, no `CA$` or `CAD`, and for es and fr no English fee line.
6. Nothing personal on a frame: the city is entered by hand, never "This Device".
7. A guard failure stops the run. A substitute show is never chosen on the fly: the data is re-planned and the run repeated.

## 3. Region, currency and language (F5)

The app takes its currency from the device region. The runner launches with `-AppleLanguages "(<lang>)" -AppleLocale "<lang>_US"`, so the
region is always US and the currency USD for every language. `_state/assert-usd.yaml` reads the Settings currency row by its accessibility
label ("My currency (USD)", generated from the app's own key) and stops the run on anything else. OCR repeats the check on every PNG
(`tools/check_frames.py`). fr-CA is not launched at all: with a CA region the app would show CAD.

## 4. Data, dates and the shoot-day SELECT (F6)

The three store artists, the show and the plan window are in `facts.env`. They are public show data, not secrets.

| Item | Value |
|---|---|
| Show for c1 c2 c3 | `EVENT_ID` in `facts.env` (artist Lakeview) |
| Favourites | Lakeview, John Scofield, TWRP (starred from search rows; no artist page is opened for them) |
| Plan | New York, `PLAN_FROM_DAY` to `PLAN_TO_DAY` (at most 7 days) |
| Search | `oliver`, expected row `.*Oliver Hazard.*` |

Rules:

- A date on a frame must be at least `MARGIN_DAYS` (28) after `RELEASE_DAY`, the day the build goes live in the store, not the day of the run.
- `SHOOT_DAY` must equal today's UTC date when a run that has production effects starts: the SELECTs must have been read the same day
  (`tools/check_facts.py --live`). Both days are `UNSET` in the repository on purpose; the lead edits them after reading production.
- The SELECTs are committed under `sql/` and are read-only: `s1` (artists and dates), `s2` (plan window and low prices), `s3` (nearby cache row),
  `e1` and `e2` (before and after counters for RUN-EFFECTS.md). They were checked with EXPLAIN against a local copy of the schema only.
- After each PNG, `tools/check_frames.py` OCRs it and fails on a date before the margin, a forbidden word, or a missing expected text.
- The rate footnote date ("rates as of ...") is by design on or before the run day and is not counted as a past-date defect.

## 5. Production effects (F4)

The full list, per run and per matrix, with the before and after queries, is `../RUN-EFFECTS.md`. In short: Home nearby loads, one
show page, trip requests, search requests, and the favourites outlook, which calls the artist-events endpoint for each favourite (Lakeview
twice per run, John Scofield and TWRP once each). That endpoint is not a pure read: it runs a Ticketmaster look-up and can write. It is
therefore gated: a run that reaches it needs `allow_effects=true` and a `facts.env` dated today. No other artist page is ever opened.

## 6. Frames

Common order: setup (`g1-setup`), chain (`g2-chain-frames` or `g2-chain-video`), tail (`g3-tail`, order c8, c7, c6). On iPad a plan-first group
(`g1b-plan-first`) runs before the tail so the list pane never shows the un-planned "Near you" dates (F6).

- c5 Settings, "Your origin": no-location card, Manual City Selection, New York selected, "My currency (USD)" visible.
- c1 "Can I make it?": the show page for `EVENT_ID` via the deep link, then the Lakeview lineup row. The row is matched `Lakeview.*` (F1); the
  star-row namesake check proves the right artist.
- c2 Total estimate: the trip sheet; wait on the id `ticket-bar-total` (F1); close with the sheet's close control.
- c3 Saved show: the Save row; the reminders offer is declined (never "Turn on reminders"); wait for the saved state.
- c8 Plan: Dates chip, city, two day cells, the Plan button; headline and shows loaded, `home-pending` gone.
- c7 Search "oliver": one `inputText`, no row opened, keyboard hidden. The Home strip "New from artists you follow" must be absent (F10): c8 and c7
  run before any favourite exists; `assertNotVisible` and an OCR check both guard it.
- c6 Favourites: three stars from search rows (each label checked for the namesake), the Favourites view, wait for the status line.

Anchors come from `strings/<lang>.json` (regex, whole-string, case-insensitive), generated from the app's catalogs by `tools/gen_strings.py`.
Where a Pressable has an `accessibilityLabel`, the key is the a11y key, not the visible text (F1). A dialog is anchored on its button
("Not now"), not its title, because iOS merges title and body into one label.

## 7. Devices

iPhone is the compact layout (bottom tab bar, bottom sheets, a grid for the plan). iPad is the expanded layout (left rail, 360 pt list, detail
pane; the breakdown is a centred modal; the plan is a list). `DEVICE` selects the branches in `_lib/nav-home.yaml` and `nav-favourites.yaml`.
The simulator gives iPad portrait 2064x2752; a landscape rotation is not available on the runner. The runner asks the Simulator to connect a hardware keyboard (F9) so no
software keyboard covers a frame; the effect on a headless runner is unproven until the ladder's keyboard probe (rung 4), and the manifest records the step.

## 8. Flow inventory

`g1-setup`, `g1b-plan-first` (iPad), `g2-chain-frames`, `g2-chain-video`, `g3-tail`, frame flows `c*.yaml`, video segments `v1..v3`, parts in
`_state/` and `_lib/`, the discover ladder in `ladder/` (rungs r1 to r8 and a recording probe), and the pilot files. The runner starts ONE Maestro
invocation per group; each start costs about 20 s, so a full run is a handful of invocations, not one per flow.
