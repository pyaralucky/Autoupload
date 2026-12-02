"""Put a built Reel series into the queue and write its review page.

usage (from the repository root): review.py WORKDIR FIRST_DATE NAME "Title"
  FIRST_DATE  YYYY-MM-DD of the first Reel; the rest follow one a day
  NAME        short name for the files, e.g. march
"""
import datetime, json, os, shutil, subprocess, sys
from PIL import Image

D, first, name, title = sys.argv[1], datetime.date.fromisoformat(sys.argv[2]), sys.argv[3], sys.argv[4]
specs = sorted(json.load(open(f"{D}/code/spec.json")), key=lambda s: s["n"])
os.makedirs("content/review", exist_ok=True)
rev = [f"# Reels for review: {title}\n", f"{len(specs)} English Reels. Nothing here is published until this pull request is merged.\n",
       "The voice-over ends on \"Follow for more skin tips\" and the video runs about 1.7 seconds longer with music only. Every Reel has its own four pictures, and the background music rotates.\n",
       "After merging, one Reel goes out each evening at 9 pm on both accounts, on the date shown, as a fourth post of the day.\n",
       "GitHub cannot play the videos inside this page. Click a video link to open it.\n"]
hist = []
for i, s in enumerate(specs):
    d = first + datetime.timedelta(days=i); q = f"{d.isoformat()}-2000-reel-{s['slug']}"; src = f"{D}/out/{s['n']:02d}-{s['slug']}.mp4"
    shutil.copy(src, f"queue/{q}.mp4")
    open(f"queue/{q}.txt", "w").write(f"{s['caption']}\n\n{s['tags']}\n@cover: 1.6\n")
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", src], capture_output=True, text=True).stdout)
    sheet = Image.new("RGB", (6 * 270, 480))
    for j, fr in enumerate((1.7 / dur, 0.27, 0.45, 0.63, 0.81, 1 - 0.7 / dur)):
        tmp = f"{D}/out/_frame.jpg"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{fr * dur:.2f}", "-i", src, "-frames:v", "1", "-vf", "scale=270:480", tmp], check=True)
        sheet.paste(Image.open(tmp), (j * 270, 0))
    sheet.save(f"content/review/{name}-{s['slug']}.jpg", quality=86)
    plain = " ".join(s["hook"]).replace("*", "")
    rev += [f"\n## {d.strftime('%a %-d %b')}: {plain}\n", f"![Frames](review/{name}-{s['slug']}.jpg)\n",
            f"Video: [queue/{q}.mp4](../queue/{q}.mp4) ({dur:.0f} s)\n", "**Voice-over**\n", "> " + " ".join(s["say"]) + " Follow for more skin tips.\n",
            "**Caption**\n", "> " + s["caption"].replace("\n\n", "\n>\n> ").replace("\n• ", "\n> • ") + "\n>\n> " + s["tags"] + "\n"]
    hist.append(f"| {d.isoformat()} | {s['label'].title()} | {plain} |")
rev += ["\n## Notes\n", "- Pictures are AI-generated (Higgsfield); the voice is an AI voice.\n", "- To drop a Reel, delete its `.mp4` and `.txt` in `queue/` on this branch before merging.\n"]
open(f"content/REVIEW-{name}.md", "w").write("\n".join(rev))
open("content/reels/history.md", "a").write("\n".join(hist) + "\n")
print(len(specs), "reels queued from", first, "to", first + datetime.timedelta(days=len(specs) - 1))
