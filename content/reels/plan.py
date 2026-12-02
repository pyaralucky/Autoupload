"""Lay out a working folder for a Reel series.

usage: plan.py SERIES.json WORKDIR

SERIES.json is a list of Reels, numbered n = 1..N in posting order:
  {"n": 1, "slug": "retinol-how-to-start", "label": "RETINOL",
   "hook": ["Starting *retinol?*", "Go slowly."],              # 1-3 lines, *gold*
   "items": [["Heading", "Sub line"], ["..", ".."], ["..", ".."]],  # exactly 3
   "note": ["Not during *pregnancy*", "or when planning one."],   # 1-3 lines
   "say": ["hook sentence", "item 1", "item 2", "item 3", "closing note"],  # 5 sentences
   "prompts": ["hook picture", "picture 1", "picture 2", "picture 3"],      # 4 subjects
   "tags": "#retinol #skincareroutine"}
The caption is built from the spoken sentences unless "caption" is given.

It writes WORKDIR/code/spec.json, lines.json (one narration clip per
sentence, key = n followed by the sentence index) and prompts.json (picture
id = n followed by h, a, b or c), and copies the music and closing clip.
"""
import glob, json, os, shutil, sys

STYLE = ("Vertical editorial photograph, no text, no logos, no readable writing. Deep navy blue surface or wall, "
         "cream linen, brass and gold accents, soft warm natural light, premium skincare-brand styling.")
VOICE = {"model": "seed_audio", "voice_type": "preset", "voice_id": "f878bf3f-115b-5842-8934-c789c7947733", "speech_rate": 0}
PICTURE = {"model": "gpt_image_2_6", "aspect_ratio": "9:16"}

def main(series, work):
    here = os.path.dirname(os.path.abspath(__file__))
    for sub in ("a", "img", "code", "out"): os.makedirs(f"{work}/{sub}", exist_ok=True)
    spec, lines, prompts, seen = [], {}, {"_style": STYLE}, set()
    for r in json.load(open(series)):
        n = r["n"]
        assert n not in seen and len(r["items"]) == 3 and len(r["say"]) == 5 and len(r["prompts"]) == 4, f"reel {n}: wrong shape"
        seen.add(n)
        assert "besra" not in " ".join(r["say"]).lower(), f"reel {n}: the doctor's name must not be spoken"
        cap = r.get("caption") or (r["say"][0] + "\n\n" + "\n".join(f"• {h}: {s[0].lower() + s[1:]}" for h, s in r["items"]) + "\n\n" + r["say"][4])
        spec.append({**{k: r[k] for k in ("n", "slug", "label", "hook", "items", "note", "say")},
                     "pics": [f"{n}{k}" for k in "habc"], "caption": cap,
                     "tags": r["tags"] + " #skincaretips #dermatology #reels"})
        for i, t in enumerate(r["say"]): lines[f"{n}{i}"] = t
        for k, p in zip("habc", r["prompts"]): prompts[f"{n}{k}"] = p
    json.dump(spec, open(f"{work}/code/spec.json", "w"), indent=1, ensure_ascii=False)
    json.dump(lines, open(f"{work}/code/lines.json", "w"), indent=0, ensure_ascii=False)
    json.dump(prompts, open(f"{work}/code/prompts.json", "w"), indent=1, ensure_ascii=False)
    # generation requests in batches of 8 (the account allows 8 jobs at once)
    os.makedirs(f"{work}/code/batches", exist_ok=True)
    keys = list(lines); ids = [k for k in prompts if k != "_style"]
    for b, i in enumerate(range(0, len(keys), 8), 1):
        json.dump({"requests": [{"index": int(k), "params": {**VOICE, "prompt": lines[k]}} for k in keys[i:i + 8]]}, open(f"{work}/code/batches/a{b:02d}.json", "w"))
    for b, i in enumerate(range(0, len(ids), 8), 1):
        json.dump({"requests": [{"index": i + j, "params": {**PICTURE, "prompt": STYLE + " " + prompts[k]}} for j, k in enumerate(ids[i:i + 8])]}, open(f"{work}/code/batches/i{b:02d}.json", "w"))
    for f in glob.glob(f"{here}/assets/music[0-9].mp3"): shutil.copy(f, f"{work}/a/")
    shutil.copy(f"{here}/assets/closing.wav", f"{work}/a/99.wav")
    print(f"{len(spec)} reels, {len(lines)} narration lines, {len(ids)} pictures; words per reel:",
          [sum(len(s.split()) for s in r["say"]) for r in spec])

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
