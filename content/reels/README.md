# Reel kit

Everything needed to make the narrated Reels. The procedure is in
[`../REELS.md`](../REELS.md); this folder holds the tools.

| File | What it does |
| --- | --- |
| `plan.py` | Turns a series file into a working folder: narration lines, picture prompts, request batches |
| `fetch.py` | Downloads each wave of finished narration and pictures |
| `build.py` | Builds the videos: hook, three points, closing note, end card, voice and music |
| `verify.py` | Checks narration clips and finished videos for missing, repeated or cut-off speech |
| `review.py` | Queues a built series by date and writes its review page |
| `remix.py` | Swaps the music on Reels already queued, leaving picture and voice alone |
| `assets/` | Eight background music tracks and the "Follow for more skin tips" closing clip |
| `history.md` | Every Reel topic made so far, so batches never repeat one |
| `*-series.json` | The scripts of each batch |

Rules the builder enforces: the voice ends on the closing line, the video
continues for 1.7 seconds after it, the sound runs the full length of the
picture, stray sounds cut off at the end of a narration clip are removed,
and a Reel stays under 40 seconds. The music rotates so consecutive Reels
never share a track.

Pictures, narration and the finished working folder are generated with
Higgsfield and are not stored here; only the queued videos are.
