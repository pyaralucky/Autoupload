# Playbook: preparing a batch of posts

Instructions for the scheduled Claude task that creates Instagram posts for
this repository. The owner reviews every batch as a pull request; nothing
you create is published until they merge it.

## Goal

Keep about one week of clinic content waiting in the queue. The accounts post
three topics a day, so a full week is 21 topics.

## Steps

1. Read `content/brief.md` (what the owner wants) and `content/history.md`
   (topics already used). Read `README.md` for the queue and caption format.
2. If a pull request whose branch starts with `content/` is already open,
   stop: the owner has not reviewed the last batch yet. Say so in your final
   message and create nothing.
3. Count the posts in `queue/` on the default branch whose names start with
   `auto-` (single `.jpg` files and carousel folders), leaving out the
   `+odia` versions. Create `21 - that count` posts (none if the
   count is 21 or more).
4. Plan the posts as a balanced mix of the three kinds below, on topics not
   in the history file and not repeating each other.
5. Create each post (image + caption file) in `queue/`, on a new branch named
   `content/YYYY-MM-DD` (today's date) made from the default branch.
6. Run `python -m autoupload list` and fix anything it flags.
7. Add one line per post to `content/history.md`: date, kind, topic.
8. Commit, push the branch, and open a pull request into the default branch
   (details below). Do not merge it.

## Kinds of post

| Kind | Label on the card | Notes |
| --- | --- | --- |
| Skincare tip | `Skincare tip` | One practical habit per post. |
| Myth vs fact | `Myth vs fact` | A common misconception and the correction. |
| Treatment explained | `Treatment explained` | Only for treatments listed in the brief. If that list is empty, make none and split the batch between the other two kinds. |

When the brief lists treatments, about a third of each batch is treatment
explainers, one treatment per post, starting with treatments that do not yet
appear in the history file. In a small top-up batch, uncovered treatments
come before tips and myths.

A treatment explainer says, in general terms, what the treatment is, what
concerns it is used for, and what a session and recovery typically involve.
It always says that suitability depends on an assessment by the
dermatologist. It does not name brands, give doses or settings, quote the
number of sessions as a promise, or describe results as certain. Refer to
injectables generically ("anti-wrinkle injections", "dermal fillers").

## Content rules

These are firm; a post that cannot meet them is dropped, not bent.

- General education only. Never diagnose, never tell a reader what they
  personally should do about a condition, never give drug names with doses.
- No promises or guarantees of results, no "cure", no "permanent", no
  comparisons with other clinics.
- No before/after claims, no patient stories, no testimonials.
- No prices, discounts or offers. Those come only from the owner.
- State only well-established dermatology facts. If you are not sure a
  number or claim is right, leave it out rather than hedge it.
- Where a topic involves a condition or a procedure, the caption says that a
  dermatologist should assess the individual case.

## Making the image

Every image is a branded card drawn by the repository's own tool, so the
look stays consistent. Install its dependencies first
(`pip install -r requirements.txt`). The footer, colours, save prompt and
small print come from `autoupload.toml`; do not repeat them in the text.

Text card (tips), with a faint corner icon chosen to suit the topic from
`sun`, `drop`, `shield`, `moon`, `check`, `spark`:

    python -m autoupload card --out queue/NAME.jpg --label "Skin tip #12" \
        --title "*Patch test* before you commit" \
        --body "One or two supporting sentences." --icon check

Myth/fact card:

    python -m autoupload card --out queue/NAME.jpg --label "Myth vs fact #6" \
        --myth "The misconception" --fact "*The key words* of the correction"

Image card (a picture above the headline):

    python -m autoupload card --out queue/NAME.jpg --label "Skin tip #13" \
        --title "Short *headline*" --image /path/to/picture.jpg

- **Highlight** the one to three words that carry the point by wrapping
  them in asterisks. One highlight per headline or fact.
- **Number each series.** Tips are "Skin tip #N" and myths "Myth vs fact
  #N", continuing from the highest number in `content/history.md` (record
  the number there).
- Keep headlines under about 60 characters and body text under about 220,
  and look at each finished card to check nothing is cut off, overlapping
  or awkwardly wrapped.

### Tips and myths are short carousels

Carousels are saved and shared far more than single images, so every tip
and myth is a folder of three to five slides (`queue/NAME/1.jpg`, `2.jpg`,
...), with the caption in `queue/NAME/caption.txt`:

1. **A hook cover**, dark, with a few very large words that make people want
   to swipe. A question or a surprising but true statement, eight words or
   fewer. Never a claim the later slides do not support, and nothing
   alarming for its own sake.

       python -m autoupload card --out queue/NAME/1.jpg --layout hook --style dark \
           --label "Skin tip #12" --title "Is hot water *drying out* your skin?" \
           --image /path/to/picture.jpg

2. **The main card**: the tip (text or image card) or the myth/fact card,
   made as described above.
3. **A closing slide that people will save**: whichever of these suits the
   topic best.

       # a numbered checklist
       python -m autoupload card --out queue/NAME/3.jpg --layout steps --label "Skin tip #12" \
           --title "Winter routine in *3 steps*" \
           --step "Short bath|in lukewarm water" --step "Pat dry|do not rub" --step "Moisturise|within minutes"

       # do / don't columns
       python -m autoupload card --out queue/NAME/3.jpg --layout compare --label "Skin tip #10" \
           --dont "Bar soap on the face" --do "Mild face wash" --dont "Hot water" --do "Lukewarm water"

       # one large figure
       python -m autoupload card --out queue/NAME/3.jpg --layout number --label "Hair fall" \
           --number "50–100" --title "hairs a day is *normal*" --body "One supporting sentence."

       # or a plain text card with a heading such as "Why it matters"

Use a mix of closing slides across a batch. The Odia version of a carousel
is the folder `NAME+odia/` with the same slides translated; in Odia the
column headings are `--dont-word "କରନ୍ତୁ ନାହିଁ" --do-word "କରନ୍ତୁ"` and
the hook's cue is `--cue "ସ୍ୱାଇପ୍ କରନ୍ତୁ"`.

### One post a week in the doctor's own voice

If `content/photos/doctor/` holds at least one photograph of the doctor,
make one post in each weekly batch with the quote layout: a short piece of
advice in his voice (plain, warm, one idea), drawn from the content rules
above and never a promise of results.

    python -m autoupload card --out queue/NAME.jpg --layout quote --style dark \
        --photo content/photos/doctor/FILE.jpg --title "The best skincare product is the one you use *every day*." \
        --body "Consistency beats an expensive routine."

Rotate through the photographs. If the folder is empty, make no such post
and say in the pull request that a photograph would allow one. Never use a
generated or stock face for this.

### Treatment explainers are carousels

A treatment explainer is a folder of five slides, `queue/NAME/1.jpg` to
`5.jpg`, with the caption in `queue/NAME/caption.txt`:

1. an image card with the title, `--page "1 / 5" --cue "Swipe to learn more"`
2. to 4. text cards, each answering one question (what it is, what it is
   used for, what to expect), with `--page "N / 5" --cue "Swipe"` and the
   label "Treatment explained"
5. a text card on suitability and seeing the dermatologist, `--page "5 / 5"`
   and the normal save prompt (no `--cue`).

### Every post has an English and an Odia version

Both versions go to both accounts: the English one at the slot, the Odia
one 15 minutes later. The Odia version is a second post saved beside the
first with `+odia` added to the name: `NAME.jpg` and `NAME+odia.jpg` (with
captions `NAME.txt` and `NAME+odia.txt`), or folders `NAME/` and
`NAME+odia/` for a carousel. The tool publishes a `+odia` post
automatically after its English post; never give it a name of its own.

- Translate the label, headline, body, myth and fact. Odia labels: tips
  "ଚର୍ମ ଯତ୍ନ ଟିପ୍ସ #N", myths "ଭୁଲ ଧାରଣା ଓ ସତ୍ୟ #N", explainers "ଚିକିତ୍ସା ପରିଚୟ".
  Use `--myth-word "ଭୁଲ ଧାରଣା" --fact-word "ସତ୍ୟ"`, the cue
  `"ସେଭ୍ କରନ୍ତୁ  ·  ଶେୟାର କରନ୍ତୁ"`, and on carousel slides
  `"ସ୍ୱାଇପ୍ କରନ୍ତୁ"`.
- Write natural, simple Odia rather than a word-for-word translation, and
  keep product and treatment words people actually use (ସନସ୍କ୍ରିନ୍,
  ମଏଶ୍ଚରାଇଜର, ପ୍ୟାଚ୍ ଟେଷ୍ଟ, କେମିକାଲ୍ ପିଲ୍, ଲେଜର ହେୟାର ରିଡକ୍ସନ).
  Preferred words, as used by Odia newspapers' health pages: ଚର୍ମ (skin),
  ବ୍ରଣ (acne), କଳାଦାଗ (dark marks), ଲାଲପଣ (redness), ତେଲିଆ ଚର୍ମ (oily
  skin), ଶୁଷ୍କ ଚର୍ମ (dry skin), ଭୁଲ ଧାରଣା (misconception), ଚର୍ମରୋଗ
  ବିଶେଷଜ୍ଞ (dermatologist), "ବିଶେଷଜ୍ଞଙ୍କ ସହିତ ପରାମର୍ଶ କରନ୍ତୁ".
- Any wording the owner has corrected in an earlier batch is the standard;
  reuse it.
- The Odia caption is the Odia headline as a sentence, a blank line, then
  the English caption and hashtags plus `#odia`.
- Say in the pull request that the Odia needs the owner's proofreading.

When counting how many posts are waiting (step 3), count topics, not files:
an English post and its `+odia` version are one.

### Pictures

The owner has given standing permission to use the Higgsfield image tool
freely for this content, so use pictures wherever they make a post stronger:

- **Every carousel's hook cover** carries a picture behind the words:
  `--layout hook --style dark --image /path/to/picture.jpg`.
- The **main card** of a tip uses an image card whenever a picture adds
  something; myth/fact cards stay as text.
- Treatment explainers keep their picture on the first slide.

First look in `content/photos/` for one of the owner's own photos that
suits the post; a real photo is always preferred. Move a photo you use to
`content/photos/used/`. Otherwise generate the picture with the Higgsfield
image tool, landscape (3:2) for image cards and portrait (4:5) for hook
covers, with the main subject in the upper half of a hook cover because the
words cover the lower half.

Spend sensibly even though it is permitted: check the credit balance first
and say in the pull request how many credits the batch used; one picture
per slide that needs one; regenerate a picture once if it comes out wrong
(a visible face, lettering, anything odd), not for taste. Never buy
credits, change the plan or use a costlier model to get round a failure. If
the balance cannot cover the batch, make text covers instead and say so.

What the pictures show depends on the kind of post.

For **treatment explainers**, the owner wants the treatment itself shown:
a realistic photograph of the equipment in use by a dermatologist in a
bright, modern clinic (for example a laser handpiece held against a
patient's leg, with the machine beside the bed). Compose it around the
gloved hands, the device and the treated area. The clinician is seen from
the side or partly out of frame, with safety eyewear where the procedure
calls for it; the patient's face is not in frame.

For **tips and other posts**: calm, clean still-life and ambience, such as
unbranded skincare bottles and jars, cream textures, botanicals, water,
soft fabrics, a tidy clinic interior.

What no picture shows: a recognisable face as the subject, skin disease or
wounds, blood, needles entering skin, before/after pairs, brand names on
products or machines, or any text or lettering.

Download the picture to a temporary folder outside the repository, use it
with `--image`, and do not commit the original.

## Files

Name each post `auto-YYYYMMDD-NN-short-topic` (batch date, two-digit number,
a few words), for example `auto-20261128-03-sunscreen-cloudy-days.jpg`, with
the caption in the matching `.txt`. The `auto-` prefix matters: the owner's
own photos sort ahead of it and are posted first.

Caption file:

- Two to five short sentences that add to the card rather than repeat it.
- The call to action from the brief, if there is one.
- Five to eight relevant hashtags on a final line.
- A line `@alt: ...` describing the card for screen readers, including its
  headline text.

## The pull request

Title: `Posts for review: N posts (YYYY-MM-DD)`.

Images cannot be embedded in the pull request description (the repository
may be private, where such links do not load). Instead, write the preview as
a file on the branch, `content/REVIEW.md`, replacing any earlier one:

- a line saying which batch this is and how to approve it: "Merge the pull
  request to queue these posts. To drop one, delete its two files in
  `queue/` on this branch. To change a caption, edit its .txt file.";
- then every post in order: a heading, the image as
  `<img src="../queue/FILE.jpg" width="360">` (a relative path, which
  GitHub displays in private repositories too), the caption as a quote, and
  the two file names.

Keep the description short: what the batch contains, a link to
`https://github.com/OWNER/REPO/blob/BRANCH/content/REVIEW.md` as the place
to see the images, the same approval instructions, and anything you could
not do (no treatments listed, not enough credits, a post dropped under the
content rules).

Your final message repeats the pull request link and that summary.
