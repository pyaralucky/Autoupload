# Reel builder

`build.py` turns a spec such as `diet-series.json` into narrated vertical
Reels: a hook over a full-screen picture, numbered points with framed
pictures, a closing note and the brand end card.

It expects a working folder with `a/` (one narration clip per sentence,
`NS.wav`, plus `99.wav` for the closing line and `music.mp3`), `img/`
(`NK.png` pictures), `code/spec.json` and `out/`. The pictures, narration
and music are generated with Higgsfield and are not stored in this repository.

Rules it enforces: the voice ends on the closing line, the video continues
for 1.7 seconds after it, stray sounds cut off at the end of a narration
clip are removed, and the whole Reel stays under 40 seconds (most are 20 to 30).

Background music rotates across the tracks `a/music0.mp3` to `a/music9.mp3`, so
consecutive Reels never share one. `remix.py` swaps the music on Reels that
are already queued without touching the picture or the voice.
