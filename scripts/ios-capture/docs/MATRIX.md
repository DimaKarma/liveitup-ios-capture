# MATRIX: run matrix, billing and dispatch inputs

## 1. Sizing

One job per (device, language). Estimated 22-25 minutes: runner prep 6-8 (checkout, Maestro download and checksum, simulator boot, app download, install),
setup about 4, chain about 4, tail about 6, diagnostics and upload 1-2. The workflow timeout is 40 minutes; the script stops itself after
`DEADLINE_SECS` (2100 s) so the upload step always runs. Two languages in one job do not fit. Video mode swaps the chain group for its recording twin
(same walk, one artist-events request), costing about 1-2 extra minutes.

## 2. Run matrix

| Phase | Runs | Inputs | Purpose |
|---|---|---|---|
| 0 Discover | 2 | `flow=discover-ladder`, `ladder_max=4`, `iphone-69` en, then `ipad-13` en | settle OPEN.md Q1-Q10 with no production effect |
| 0b Ladder 5-8 | 1-2 | `ladder_max=8`, `allow_effects=true`, iPhone en | the first production-effect rungs, once |
| 1 Pilot full | 1 | `flow=full-frames`, `allow_effects=true`, iPhone en | prove the chain, read every frame |
| 2 Required set | 6 | `flow=full-video`, {iphone-69, ipad-13} x {en, es, fr} | store frames and previews for en-US, es-ES, es-MX, fr-FR, and fr-CA from fr |
| 3 Retakes | up to 4 | any failed cell | re-planned data or a flow fix |

Minimum: 2 + 1 + 6 = 9 runs plus retakes (fr-CA ships from fr, so no separate fr-CA runs). The cells may run in parallel on independent runners, but the
workflow has one concurrency group (one running, one pending), so dispatch is effectively serial.

## 3. Billing note (F8)

The audit found the repository private, where macOS minutes bill at 10x: about 11 runs x 25 minutes is roughly 2,750 billed minutes. The pilot
README says the repository is public, where standard runners are free. These two statements disagree. Before the first full run, read the repository
visibility and the billing page and record which is true; if it is private, count the budget first.

## 4. Dispatch inputs (workflow_dispatch)

| Input | Values |
|---|---|
| `artifact_sha256`, `expect_version` | the SHA-256 and version of the simulator build; its URL is the repository secret `IOS_SIM_ARTIFACT_URL`, never an input, so it stays out of public logs |
| `device` | `iphone-69`, `ipad-13` |
| `lang` | `en`, `es`, `fr` |
| `flow` | `discover`, `discover-ladder`, `00-pilot-city-home`, `full-frames`, `full-video` |
| `ladder_max` | `1` to `8` (discover-ladder only; rungs 5 and up have production effects) |
| `allow_effects` | `true` only for full-frames, full-video and ladder rungs 5+, with `facts.env` dated today |
| `runner` | `macos-15`, `macos-26` |

## 5. Discover ladder

Rungs 1-4 have no production effect: r1 city, r2 home (then the recording probe), r3 plan, r4 search (stops before the keyboard is hidden to probe it).
Rungs 5-8 call the artist-events endpoint and need `allow_effects`: r5 chain (deep link, show page), r6 trip sheet, r7 save, r8 favourites. Each rung is
its own Maestro invocation with a hierarchy dump and a screenshot, and the job stops at the first failed rung and uploads the dump.

## 6. CI

A lint job on `ubuntu-latest` runs before every capture: `bash -n`, the flow lint, the facts structure check, and the self-tests of the frame checker,
the mark converter and the device picker. `tools/gen_strings.py --check` needs the app's catalogs and is run by hand before a dispatch.
