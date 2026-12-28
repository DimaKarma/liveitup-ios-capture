# Production effects of a capture run (audit F4)

The capture drives the real app against the real production API, so every run is traffic from a reader. This file lists every call a run
makes, which of them write, what to read before and after, and when a run is void. **Nothing in this file has been run:** the SQL
files in `sql/` parse and plan against the app's migration schema on a local database (checked 2026-12-05), but they have never been
executed against production, and the counts below come from reading the app's code, not from a measured run. The first ladder runs
turn the "counted" column into numbers (README, "Discover ladder").

## 1. What a run calls

| Call | Made by | Writes? | Per full run | Notes |
|---|---|---|---|---|
| `GET /v1/events/nearby` (Home) | Home after the city, after the plan, on return | On a cache miss: the nearby tile row (`nearby_events_cache`) and warm-up queue entries | 2-3 | Same as any reader. `sql/s3-nearby-cache.sql` says whether the New York tile is fresh. |
| Open-Meteo city search | the device, in Settings and the Dates sheet | no (not our server) | 2 | Rows come first from a bundled list. |
| `GET /v1/places` | plan city text | no | 1 | |
| plan feed | "View shows" in the Dates sheet | no | 1 | A date-ranged Home request. |
| `GET /v1/search/artists?q=` | star searches `lakeview`, `john scofield`, `twrp`; search frame `oliver` | no | 4 or more | The app may debounce while `inputText` types; the ladder counts it. |
| `GET /v1/events/<EVENT_ID>` | the deep link to the Lakeview show | no | 1 | |
| `GET /v1/events/<EVENT_ID>/trip` and `/v1/trip` | show page, artist page card, sheet | no | 2-3 | Prices come from caches the server already holds. |
| **`GET /v1/artists/<Lakeview id>/events`** | the lineup row opens the Lakeview artist page | **yes: not a read** | **1** | Runs a Ticketmaster look-up, may re-point links between namesake rows, and stores events. |
| `GET /v1/artists/<Lakeview id>` | the same artist page | no | 1 | The profile. |
| **`GET /v1/artists/<id>/events`, per favourite** | the Favourites screen (favourites outlook, `use-favourite-outlook.ts`) | **yes, same as above** | **Lakeview 1, John Scofield 1, TWRP 1** | So Lakeview is asked twice per run in total. |
| `POST /v1/app-count` | the app's anonymous funnel counters (screen views, alerts-offer steps) | yes: day counters, no row about a person | Home several, event-detail 2, artist-profile 1, alerts offer shown and declined once | Global counters: `sql/e2-counters.sql` before and after gives an upper bound. |
| `POST /v1/follows/new-events` | the Home strip once a favourite exists | no | 0-3 | Read-only on the server. Its strip is kept out of the frames (c8 and c7 are taken before any star). |

Totals, with the artist-events calls only (the writing ones): **Lakeview 2, John Scofield 1, TWRP 1 per full run.** Per mode:

| Mode | Lakeview events | Scofield | TWRP | Other artist pages |
|---|---|---|---|---|
| `discover`, `00-pilot-city-home`, ladder up to rung 4 | 0 | 0 | 0 | 0 |
| ladder rungs 5-7 | 1 | 0 | 0 | 0 |
| ladder rung 8 | 2 | 1 | 1 | 0 |
| `full-frames`, `full-video` | 2 | 1 | 1 | 0 |
| `site-pairs` (website light+dark pairs, iPhone en; no favourites, no c6) | 1 | 0 | 0 | 0; plus `GET /v1/events/<TBA_EVENT_ID>` and its trip (reads), no lineup row, no artist page |

Planned set after the audit (fr-CA ships from `fr`): two ladder runs (iPhone and iPad, English), one full pilot (iPhone, English), six
required runs (iPhone and iPad times en, es, fr): at most **18 Lakeview, 9 John Scofield, 9 TWRP** artist-events calls in all, before any retake.

### The iPhone Duo probe (flows `duo-a`, `duo-b`)

`duo-a` (no `allow_effects`): a reader's Home load after the city, the city search, the app's anonymous counters. No artist page, no
artist-events call, nothing is starred or saved.

`duo-b` (needs `allow_effects` and a same-day `facts.env`): the show and artist pages of Lakeview (1 artist-events call), the show saved
on the simulator only, the three store artists starred (the Favourites screen asks each once), and one of them, Lakeview, opened from
Favourites (at most 1 more). So Lakeview 2 or 3, John Scofield 1, TWRP 1. Before and after: section 3 and section 4, as for a full run.

## 2. Gates the script enforces

- `ladder` rungs 5 to 8 and every `full-*` mode refuse to start unless the workflow input `allow_effects` is `true`.
- Every `full-*` mode and ladder rung 5 or higher run `tools/check_facts.py --live`: `SHOOT_DAY` in `facts.env` must equal today's UTC date,
  `RELEASE_DAY` must be a real date, the plan window must start at least `MARGIN_DAYS` after it, and the dates written in `sql/` must equal the facts.
  That is the proof that the SELECTs of section 3 were read the same day.
- After the run, `tools/check_frames.py` fails the job on any frame size other than the device's, any date earlier than `RELEASE_DAY + MARGIN_DAYS`
  (rate footnote exempt), a forbidden string (CA$, CAD, the update page, the Home strip on c7 and c8) or a missing expected string.

## 3. Before a run (read-only production queries, by the lead)

One SELECT per file, through the read-only production query tool. Save each result next to the run.

1. `sql/s1-shootday-artists.sql`: the three artists' upcoming shows. Every row `margin_ok = true`, `withdrawn = false`, `is_store_show = true` for the Lakeview
   row of the store show, and `same_name_rows = 1` for each name (a larger number is a namesake: read the ids before the run).
2. `sql/s2-plan-window.sql`: the plan window around New York. `priced_le5_or_free` must be 0 on every day, else use the fallback window (and edit `facts.env` and the
   two literals in this file together; the check refuses a mismatch).
3. `sql/s3-nearby-cache.sql`: the New York tile. `fresh = true` on every source row means the first Home load writes nothing; otherwise note that it warms the tile.
4. `sql/e1-artist-effects.sql` and `sql/e2-counters.sql`: the BEFORE baseline.
   For `site-pairs` also `sql/s4-site-tba-event.sql`: the Lakeview row and the TBA_EVENT_ID rows both `withdrawn_at` null; Lakeview `price_min` set and
   `artist_first_upcoming` = its `local_date` (the trip card shows only for the first upcoming show); the TBA event `price_min`, `price_max` and
   `price_est_min` all null (else the c9 frame would carry a price: re-plan the TBA pick, never substitute on the fly).
5. Edit `facts.env`: `SHOOT_DAY` = today's UTC date, `RELEASE_DAY` = the day the build goes live; and the two literals in `sql/s1-shootday-artists.sql`
   (`RELEASE_DAY`, `MARGIN_DAYS`). Review, commit, dispatch.

## 4. After the first full run

Run `e1` and `e2` again and diff against the baseline.

- `same_name_rows` stays 1 for each of the three names. A new artist row is a twin: stop, do not run again.
- `links_all` and `upcoming_live` of each artist are unchanged or grew by a few rows of that same artist. A drop, or links appearing on a namesake, is a re-point: stop.
- `max_event_fetched_at` moved to the run time (the look-up ran) and `tm_attraction_event_ids_total` did not fork into a second attraction row.
- `e2`: the screen-view and alerts-offer counters moved by about the numbers in section 1; any `enabled` step is a bug in the flows, stop.

## 5. A run is void when

- the Maestro command log (`diagnostics/maestro-tests`) shows a tap on a never-tap control (README, "Safety rules"), or
- any artist page other than Lakeview was opened (the favourites outlook reads the other two without opening a page), or
- the baseline diff in section 4 shows a twin or a re-point.

A void run is reported, not hidden, and not repeated until the cause is found.
