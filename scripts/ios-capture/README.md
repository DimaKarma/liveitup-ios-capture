# iOS simulator capture (pilot)

Raw screenshots and a short recording of the Live it UP iOS SIMULATOR build, taken on a GitHub macOS runner with
Maestro. No Mac, no owner device, no secret. Composing store cards stays with the compose scripts and the partner
review; this only produces raw captures.

Files:

- `.github/workflows/ios-sim-capture.yml` - manual trigger only, `contents: read`, actions pinned by commit SHA.
- `scripts/ios-capture/run-capture.sh` - validates inputs, downloads and checks the app, boots a simulator, runs the flow.
- `scripts/ios-capture/flows/discover.yaml` - fallback of the discover mode (no taps).
- `scripts/ios-capture/flows/00-pilot-city-home.yaml` - Home with a manual city (Paris), English only.

## Usage

1. Find a finished iOS simulator build of the version to capture (`eas build:list --platform ios --profile preview`,
   read-only). Take its artifact URL (`https://expo.dev/artifacts/eas/<name>.tar.gz`), download it once, and compute
   its SHA-256. Do not start an EAS build for this without the lead.
2. Run discover first (no taps, dumps the accessibility hierarchy and a screenshot):

   `gh workflow run ios-sim-capture.yml -f artifact_url=<url> -f artifact_sha256=<sha> -f expect_version=1.5.2 -f device=iphone-69 -f lang=en -f flow=discover`

3. Then the pilot flow with `-f flow=00-pilot-city-home -f lang=en`.
4. `gh run watch --exit-status`, then `gh run download <id> -D <folder>` and hash every file against `SHA256SUMS`.

The result artifact holds `home-light-iphone69-en.png`, `home-light-iphone69-en.mov` (pilot only),
`manifest.json` (device, runtime, Xcode, flow, UTC times, sha256 of every file, counted screens, external calls),
`SHA256SUMS`, `run.log` and `diagnostics/`. Diagnostics are copied on every exit path. Retention is 3 days.

## Safety rules

- Inputs reach the script only through `env:`; the script checks the URL (`https://expo.dev/artifacts/eas/*.tar.gz`),
  the SHA-256, the version, and allowlists for device, language and flow. The app's SHA-256 must match before it is
  unpacked, and Maestro is a pinned release zip checked against a constant in the script.
- The pilot opens Home only: no artist page, no event page. Home does user-equivalent writes on a cache miss
  (nearby cache, artist warm-up queue), the same as any reader. Check first that the city's tile is cached (a
  production read, by the lead).
- Never tap: tickets, outbound links, share, Follow, bell, alerts "Turn on", "This Device", "Allow", rate, calendar.
  The location disclosure is declined with "Not now"; the city is chosen by hand.
- One app launch per run, one city search typed in a single `inputText`, no loops, no retries inside a flow.
- Public repository: the artifact is downloadable by any signed-in GitHub user. Never show real favourites or any
  personal data. The app artifact URL appears in the public run inputs (accepted by the lead).
- Simulator captures are not real-device captures: flag them to the partner review before any store use.

## Unverified until the discover run

How iOS exposes testIDs (`near-list`, `near-title`, `home-pending`) to Maestro; whether the city row's label
`Select Paris` is what Maestro sees; the exact back control on Settings; the `simctl privacy reset all` syntax on the
runner; the runtime and device type the runner offers.

## Rollback

Delete `.github/workflows/ios-sim-capture.yml` and `scripts/ios-capture/` in one scanned commit, `gh run delete` the
runs; artifacts expire after 3 days. No production, store or secret change was made.
