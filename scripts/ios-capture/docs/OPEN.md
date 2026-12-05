# OPEN: decisions and unverified items

Nothing in this scenario has run end to end. Items are either decisions that belong to the store owner (D) or assumptions that the discover ladder
settles (Q).

## Decisions

- D1 Are simulator captures acceptable as store cards at all? Earlier cards came from real devices (font rendering, status bar and location differ).
  Recommendation: yes for UI frames and previews, after the reviewer compares the pilot frame with a device frame.
- D2 Sizes. The simulator gives 1320x2868 (6.9") and 2064x2752 (iPad 13", portrait); the existing set was composed for 1290x2796 and 2048x2732. Every compose crop
  must be re-derived; the reviewer decides whether the 6.9" frame goes into the 6.7" slot by rescale. No landscape iPad frame exists.
- D3 Locales. One `es` capture serves es-ES and es-MX; one `fr` capture serves fr-FR and fr-CA. OPEN CHECK: the 51 fr-CA overlay keys must be compared with the words that
  appear on frames; if any shows, fr-CA needs its own take (and a run with a US region, never CA, to avoid CAD).
- D4 Card c6 was held for es and fr earlier; this scenario retakes it in all languages. The reviewer decides whether to restore it.
- D5 Card c4 stays dropped.
- D6 Production hazard: the artist-events endpoint runs a Ticketmaster look-up and may write. Accepted only for the three store artists, once per favourites outlook and
  chain, gated by `allow_effects` and a same-day `facts.env`. If the owner refuses, localized chain frames are lost.
- D7 Video audio: music in by default. A silent preview needs a store rule quoted from the store's own page.
- D8 fr-CA video titles where they differ from fr need the reviewer's approval.
- D9 If the shoot-day SELECT shows a show less than the margin ahead, the pick is replaced and all chain cards are retaken.
- D10 Billing: repository visibility versus billing (MATRIX.md section 3).

## Unverified (resolved by the ladder)

- Q1 Which test ids iOS exposes (`plan-trip-button`, `ticket-bar-total`, `my-shows-save`, `dates-chip`, `day-<date>`, `home-pending`). Every flow has a text fallback.
- Q2 Maestro 2.13.0 selectors: whole-string case-insensitive regex, `below:` with `index`, `scrollUntilVisible`, `runFlow when`, `label:` on `runFlow`, env in `text:`, `repeat while`.
- Q3 `takeScreenshot` to an absolute path; the script otherwise moves the PNG from the test output folder.
- Q4 Whether `-AppleLanguages "(fr)"` with `fr_US` selects the right catalog and keeps USD.
- Q5 The Open-Meteo city search from the runner IP.
- Q6 Day-cell ids in the Dates sheet and the number of "Next month" taps to reach the plan month.
- Q7 The `simctl privacy ... reset all` syntax and the prompts after it.
- Q8 Exact counts of trip, nearby and search calls (read from the app or API log during the ladder).
- Q9 Layout: no ellipsis on the long es and fr strings; iPad split view and modal behaviour.
- Q10 `startRecording` on iOS: app only (no runner app), codec, variable frame rate, interaction with `takeScreenshot`, and the commands-log JSON shape that
  `marks_to_offsets.py` reads.
- Q11 Dynamic Island and the status bar inside the 886x1920 crop.
- Q12 The store's preview rules (length, resolutions, audio, footage) are quoted from the store's page in the final storyboard before the reviewer is asked.
- Q13 Per-locale video titles come from the existing storyboards; none are invented here.
- Q14 A price at or under USD 5 in the plan window trips the price gate; the SELECT shows it before the run.
- Q15 The reminders offer's decline text in es and fr.
- Q16 Whether `openLink` shows the system "Open in Live it UP?" dialog every run (the flow taps Open only when it shows) and that it is gone before recording starts.
- Q17 A reusable simulator build of the target version on the default branch; no new build without the owner.
- Q18 Brew `tesseract` installs on the runner in the background; hardware-keyboard disconnect works; the position tap lands on the back control; day cells exist as assumed.

## Known simplifications

- The flow lint proves what a flow could press, not what Maestro does at run time. The Maestro command log of each run is the second check (zero ticket or share taps).
- Strings are generated from the catalogs at one commit; a catalog change after the build puts the flows out of step. Regenerate and compare before dispatch.
- Segment timings come from the storyboard and are not measured until the first recording.
