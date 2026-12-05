# iOS simulator capture

Raw store frames and short recordings of the Live it UP iOS SIMULATOR build, taken on a GitHub macOS runner with Maestro. No Mac, no
owner device, no secret. Composing store cards, captions, music and uploads happen elsewhere; this only produces raw captures and the data to cut them.

Status: the pilot (Home with a manual city) is proven green. The full scenario (frames, video segments, discover ladder) is built and linted but NOT run:
every selector is unverified until the ladder has run (`docs/OPEN.md`).

## Layout

- `.github/workflows/ios-sim-capture.yml` - manual trigger only, `contents: read`, actions pinned by commit SHA, one concurrency group, a lint job before the capture job.
- `scripts/ios-capture/run-capture.sh` - validates inputs, downloads and checks the app, boots the simulator, runs the groups, checks sizes and frames, writes the manifest.
- `flows/` - Maestro flows: groups (`g1`, `g1b`, `g2`, `g3`), frames (`c1`..`c8`), video segments (`v1`..`v3`), parts (`_state/`, `_lib/`), the ladder (`ladder/`), the pilot.
- `strings/`, `STRINGS.md` - per-language strings generated from the app's catalogs by `tools/gen_strings.py` (accessibility keys where a Pressable has a label).
- `facts.env`, `sql/` - shoot-day facts and the read-only SELECTs that must be read the same day.
- `RUN-EFFECTS.md` - every production call a run makes, with before and after queries.
- `tools/` - flow lint, facts check, frame checks (size, OCR date and text scan, crop plan), mark converter, device picker, manifest writer.
- `docs/` - SCENARIO, VIDEO, MATRIX, OPEN.

## Modes (`flow` input)

| flow | What it does | Production effect |
|---|---|---|
| `discover` | boot, launch, dump the accessibility hierarchy and one screenshot, no taps | none |
| `discover-ladder` | runs rungs 1..`ladder_max`, each with a dump and a screenshot, plus a recording probe after rung 2 | none for rungs 1-4; rungs 5-8 need `allow_effects` |
| `00-pilot-city-home` | the pilot: Home with a manual city (iPhone, English) | Home nearby load |
| `full-frames` | the seven frames per language | yes: needs `allow_effects` and a same-day `facts.env` |
| `full-video` | the same walk with three recorded segments and mark offsets | yes: same gate |

## Usage

1. Find a finished iOS simulator build (`eas build:list --platform ios --profile preview`, read-only). Take its artifact URL
   (`https://expo.dev/artifacts/eas/<name>.tar.gz`), download it once and compute its SHA-256. Do not start an EAS build for this.
2. Check the repository's visibility and billing (`docs/MATRIX.md` section 3).
3. Discover first, no production effect:

   `gh workflow run ios-sim-capture.yml -f artifact_url=<url> -f artifact_sha256=<sha> -f expect_version=1.5.2 -f device=iphone-69 -f lang=en -f flow=discover-ladder -f ladder_max=4 -f allow_effects=false`

4. Before any run with effects: read the SELECTs in `sql/` against production, edit `SHOOT_DAY` (today, UTC) and `RELEASE_DAY` in `facts.env`, commit, then dispatch with `allow_effects=true`.
5. `gh run watch --exit-status`, `gh run download <id> -D <folder>`, hash every file against `SHA256SUMS`.

The result artifact holds `shots/` (PNGs), `videos/` (segments and `offsets.json`), `manifest.json` (device, runtime, Xcode, flow, UTC times, sha256 of every file,
group timings, effects flag), `SHA256SUMS`, `run.log`, `groups.tsv` and `diagnostics/`. Diagnostics and the manifest are written on every exit path. Retention is 3 days.

## Rules the checks enforce

- Inputs reach the script only through `env:`; the URL, SHA-256, version and every allowlisted value are validated; the app's SHA-256 must match before unpacking;
  Maestro is a pinned release zip checked against a constant.
- Never tapped: tickets, flights, stays, transfers, outbound links, share, rate, Follow, bell, alerts "Turn on", "This Device", "Allow", calendar, merch, eSIM,
  reset and delete rows. `tools/lint_flows.py` holds the tap allowlist and also resolves tapped strings against these words; it fails on an unpaired recording, a duplicate MARK
  label, a screenshot outside `${SHOTS}/`, a coordinate tap or swipe outside the two permitted files, or coverage below a floor.
- Currency: the region is always US, so every language shows USD; a flow asserts "My currency (USD)" and OCR repeats it. fr-CA ships from `fr`.
- Dates: every date on a frame must be at least 28 days after `RELEASE_DAY`; `SHOOT_DAY` must be today's UTC date for a run with effects.
- Sizes: PNGs are asserted at 1320x2868 (iPhone 6.9") and 2064x2752 (iPad 13"); the crop plan is recorded, never applied.
- Time: the script stops itself after `DEADLINE_SECS` (2100 s), five minutes before the 40-minute job timeout, and does not start a group that cannot finish.
- Public repository rule: never show real favourites or personal data; no emails, tokens, PIN or LAN addresses in any file.
- Simulator captures are not real-device captures: flag them to the store review before any store use.

## Unverified until the ladder

Which test ids iOS exposes; `takeScreenshot` to an absolute path; `startRecording` on iOS and the commands-log JSON shape; `brew install tesseract` on the runner;
the hardware-keyboard step on a headless runner; the position tap on the back control; the day-cell ids in the Dates sheet. Full list: `docs/OPEN.md`.

## Rollback

Delete `.github/workflows/ios-sim-capture.yml` and `scripts/ios-capture/` in one scanned commit and `gh run delete` the runs; artifacts expire after 3 days.
No production, store or secret change is made by this repository.
