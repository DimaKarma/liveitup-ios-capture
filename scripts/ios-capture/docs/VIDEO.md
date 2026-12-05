# VIDEO: app preview footage from the simulator

Status: design plus the recording flows (`v1`, `v2`, `v3`, `g2-chain-video`). `startRecording` on iOS and the commands-log shape are
unverified until the recording probe has run (ladder rung `rp`, OPEN.md Q10). Composition, captions, music and the final encodes are done
outside this repository; this scenario only produces raw segments and cut points.

## 1. Deliverables per language and device

| Device | Final canvas | Source footage | Length |
|---|---|---|---|
| iPhone 6.9" | 886x1920 | 1320x2868 | 19.467 s (inside the store's 15-30 s window) |
| iPad 13" | 1200x1600 | 2064x2752 | 19.467 s |

Crop factors (F3):

- iPad: 2064x2752 to 1200x1600 is ONE uniform factor of 0.5814 on both axes (both aspect ratios are 0.75). No crop. The 0.75 is the aspect, not the scale.
- iPhone: scale to width 886 (factor 0.67121) gives 886x1925; crop 5 px from the top to 886x1920. The simulator's status bar override
  (time 9:41, full battery and bars) is set by the runner. Whether the 5 px crop touches the Dynamic Island is checked on the first segment (OPEN.md Q11).

## 2. Frames are written only on change (F3)

`simctl recordVideo` writes a frame only when the screen changes, so a still screen produces no frames and a trailing hold is lost. Rules for every segment:

1. End each segment on a VISIBLE change. `_lib/nudge.yaml` (a small scroll that moves the content) does this; `_lib/hold-1s/2s/3s.yaml` are waits that
   make the point in time but add no frames.
2. A hold that the storyboard needs is BUILT IN POST from a still: take the last frame before the hold (or the PNG from the frame flow) and
   repeat it for the beats it needs. Never rely on the recording to contain a still.
3. Every segment starts with a labelled mark (`MARK a-<name>`) so the cutter can find the start without guessing.

## 3. Marks to offsets (F3)

Flows label steps `MARK <name>`. Maestro writes its command log with timestamps; `tools/marks_to_offsets.py` converts each mark to an offset from the
recording start (first non-black frame = 0) and writes `mark-offsets.json` next to the segment. Its self-test runs in CI; the shape of Maestro's
commands JSON is unverified (OPEN.md Q10), so the run keeps the raw log as an artifact and the tool fails loudly on an unknown shape.

## 4. Cutting on the PC

1. Verify every file against the run's `SHA256SUMS`; probe with ffprobe (h264, size, duration).
2. Normalise to constant frame rate: `-fps_mode cfr -r 30 -pix_fmt yuv420p` (the old `-vsync cfr` is deprecated).
3. Cut by the mark offsets, with a 3-frame handle; build every hold from stills (section 2).
4. As a cross-check, run a scene-change detector over the normalised file and confirm that each mark falls within 2 frames of a detected change; a mark
   with no change near it means the hold was lost or the mark is wrong.
5. Remove the reminders-offer interval in segment C (decline step) by cutting between the Save-tap mark and the saved mark, joined with a 4-frame dissolve.
6. Scale and crop per section 1.

## 5. Storyboard (7 shots, 40 beats, 584 frames at 30 fps)

Beat length 0.486675 s (the bed's beat grid). Shots: 1 Hook (5 beats), 2 Question (6), 3 Show (7), 4 Breath (2), 5 Answer (8), 6 Save (6), 7 End card (6).
Shots 1-3 come from segment A, 4-5 from B, 6 from C; the breath and the end card are made in post. Footage is the app only: no hands, no device frame, no touch dots,
no simulator chrome, no keyboard, no system dialog, no spinner, no `CA$`, no English fee line in es and fr.

## 6. Gates and rules carried from the store profile

The store profile of the media gates applies to the finished file (OCR for forbidden words and prices, dash check, end card, caption safe zone, loudness
-14 LUFS and true peak -1 dBTP measured after the AAC encode, black frames, wording lint on our own captions). The app's own words on its real
screen are excused only inside the declared live-screen spans. Every other forbidden word stays a hit; that is why the reminders offer sheet is cut and
why the notification card is not produced. A video goes to the reviewer once, finished, with file names, versions and sha256.

## 7. Recording fallback

If Maestro's recorder is unusable on iOS, the runner can start `xcrun simctl io <udid> recordVideo --codec=h264 --force` itself before group 2 with a
2-second warm-up and the cutter trims the head at the first mark. The probe flow (`ladder/rp-record-probe.yaml`) decides which path is used.
