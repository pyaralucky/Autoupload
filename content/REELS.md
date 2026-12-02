# Playbook: the monthly Reel batch

A scheduled task runs this on the 10th of each month. It keeps a Reel going
out every evening by preparing the next 30 before the queue runs dry. It
never publishes: it opens a pull request and waits for approval.

## 1. Decide whether a batch is needed

```
git pull
ls queue/*-2000-reel-*.mp4 | sort | tail -1
```

The date at the start of the last file name is the last scheduled Reel.

- **More than 21 days away:** do nothing. Reply "Reels are scheduled through
  DATE; no batch needed yet" and stop.
- **21 days or less (or none queued):** prepare 30 Reels, the first dated the
  day after the last scheduled one (or tomorrow, if none are queued).

If an earlier Reel pull request is still open and unmerged, do not make
another batch: remind the user it is waiting and stop.

## 2. Choose 30 topics

- Read `content/reels/history.md` and `content/brief.md`. Never repeat a
  topic in the history; a new angle on an old subject is fine if the three
  points are different.
- Group the 30 into four weekly themes plus two closing topics. Think about
  the season in Odisha for the dates the Reels will run (summer heat and
  sweat from March, monsoon and fungal infections from June, festivals,
  winter dryness from December).
- Treatment Reels only for treatments listed in `content/brief.md`;
  explanatory, with no prices and no promised results.

## 3. Write the series file

Save `content/reels/SERIES-NAME.json` in the format described at the top of
`content/reels/plan.py`. For each Reel:

- **Five spoken sentences:** a hook, three points, a closing note. 40 to 60
  words in total. Plain, conversational, one idea per sentence.
- **On-screen text:** the hook in one to three short lines, three points
  each with a heading and a sub line, the closing note in one to three lines.
  Mark the key words with `*asterisks*`.
- **Four picture subjects:** one for the hook and one per point. Every
  picture in the batch must be different. No faces. For a skin condition,
  show neutral objects (a cream tube, a magnifying glass, a towel) rather
  than the condition itself: generated pictures of skin disease are
  unreliable.
- **Tags:** three or four topic hashtags; the builder adds the common ones.

Voice rules that the user has set:

- The doctor's name is **never spoken**. It appears only as text on the end
  card. `plan.py` refuses a script that contains it.
- The narration ends with the closing line "Follow for more skin tips",
  which is added automatically, followed by a pause. Do not write it into
  the five sentences.
- Normal talking speed, the "Willow" voice. Both are set in `plan.py`.

Medical rules:

- General awareness only; no diagnosis, no doses, no brand names.
- Cautious wording where evidence is limited ("may", "for some people",
  "often linked"), and say plainly what a tip cannot do.
- Always name the sign that needs a doctor.
- Extra care with pregnancy, babies, steroid creams and anything a patient
  might act on instead of seeing a doctor.

## 4. Generate

```
python3 content/reels/plan.py content/reels/SERIES-NAME.json WORK
```

`WORK` is a new folder in the scratchpad. This writes the narration lines,
picture prompts and ready-made request batches of eight
(`WORK/code/batches/a01.json` for narration, `i01.json` for pictures).

The Higgsfield account runs at most **eight jobs at a time**, so generate in
waves: submit one batch with `generate_audio_batch` or
`generate_image_batch`, then run

```
python3 -I content/reels/fetch.py WORK key=JOB_ID key=JOB_ID ...
```

with the keys and job ids from the reply (narration key = the request index;
picture key = `i` plus the request index). It waits for the wave and
downloads it. Only then submit the next batch.

To avoid retyping every request, copy the batch files into the Higgsfield
sandbox (commit the series on a branch, then fetch the raw files there with
`sandbox_exec`) and pass `{"ref": "sandbox:PATH#/requests"}` as `requests`.

Expect about 155 credits for 30 Reels. **If the permission system blocks
generation, stop and tell the user; do not look for another route.** A job
that fails is retried once.

## 5. Check the narration

```
python3 -I content/reels/verify.py WORK spec.json clips
```

It transcribes each clip and flags any that look wrong. Read every flagged
line. Many flags are only the recogniser mishearing an unusual word
("amla", "niacinamide"); those are fine. **Re-record a line when the
transcript shows words that are not in the script, a phrase said twice, or
words missing.** Move the bad clip aside, generate that sentence again, and
check again. If a phrase is slurred twice, reword the sentence in the series
file and run `plan.py` again.

## 6. Build and check the videos

```
python3 content/reels/build.py WORK
python3 -I content/reels/verify.py WORK spec.json videos
```

Each Reel must show `ok`: sound as long as the picture, the voice intact to
its last word, the closing line heard, and a pause after it. Reels run 20 to
40 seconds; most are under 30. Look at the picture check sheets and replace
any picture that contradicts the script (for example fish in a vegetarian
Reel).

## 7. Open the pull request

On a new branch `content/YYYY-MM-DD-reels` from the default branch:

```
python3 content/reels/review.py WORK FIRST_DATE NAME "Title"
python3 -m autoupload list | tail -1        # must show 0 with problems
```

Commit the series file, the queued videos and captions, the review page and
the updated history, push, and open a pull request titled "Reels for review:
TITLE (30 Reels, FIRST to LAST)". Link the review page in the description.
**Never merge it.** Send the user the videos and a short summary: the
themes, the lines that were re-recorded, the points that most need a
doctor's eye, and the credits spent.

## What merging does

Each Reel is named `DATE-2000-reel-SLUG.mp4`, so it is held until 8 pm on
its date. The "Instagram daily Reel" task publishes it at 9 pm as a fourth
post of the day, on both accounts, without using one of the three picture
slots.
