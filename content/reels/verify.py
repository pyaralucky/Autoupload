"""Check narration completeness.

verify.py WORKDIR SPEC clips   - each raw sentence clip against its text
verify.py WORKDIR SPEC videos  - each finished video: sound runs full length and
                                 the closing line is heard, followed by a pause
"""
import difflib, json, re, subprocess, sys
import numpy as np
from pocketsphinx import Decoder

D, SPEC, MODE = sys.argv[1], sys.argv[2], sys.argv[3]
dec = Decoder(samprate=16000)
norm = lambda t: re.sub(r"[^a-z ]", "", t.lower().replace("-", " ")).split()

def pcm(path, sr=16000):
    return subprocess.run(["ffmpeg", "-loglevel", "error", "-i", path, "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"], capture_output=True).stdout
def hear(raw):
    dec.start_utt(); dec.process_raw(raw, full_utt=True); dec.end_utt()
    return [(s.word.split("(")[0], s.start_frame / 100, s.end_frame / 100) for s in dec.seg() if not s.word.startswith(("<", "["))]

bad = 0
for r in json.load(open(f"{D}/code/{SPEC}")):
    n = r["n"]
    if MODE == "clips":
        for i, text in enumerate(r["say"]):
            raw = pcm(f"{D}/a/{n}{i}.wav"); x = np.frombuffer(raw, dtype=np.int16).astype(float)
            f = 160; e = np.array([np.sqrt((x[k:k + f] ** 2).mean()) for k in range(0, len(x) - f, f)])
            v = np.where(e > 250)[0]; speech = (v[-1] - v[0]) * 0.01
            want = norm(text); got = [w for w, _, _ in hear(raw)]
            ratio = difflib.SequenceMatcher(None, want, got).ratio()
            wps = len(want) / max(speech, 0.1)
            # too fast to have said every word, or the recogniser heard far fewer words
            # repeated words: the voice sometimes says a phrase twice
            rep = any(got[k:k + 2] == got[k + 2:k + 4] or got[k:k + 3] == got[k + 3:k + 6] for k in range(len(got) - 3))
            slow = wps < 1.75 and len(want) >= 6
            flag = wps > 4.2 or len(got) < 0.7 * len(want) or ratio < 0.45 or len(got) > 1.2 * len(want) + 1 or rep or slow
            if flag: bad += 1
            if flag or "-v" in sys.argv:
                print(f"{'CHECK' if flag else 'ok   '} {n}{i}: {speech:.1f}s, {wps:.1f} words/s, match {ratio:.2f} | want: {text} | heard: {' '.join(got)}")
    else:
        p = f"{D}/out/{n:02d}-{r['slug']}.mp4"
        dur = [float(v) for v in subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=duration", "-of", "csv=p=0", p], capture_output=True, text=True).stdout.split()]
        raw = pcm(p); x = np.frombuffer(raw, dtype=np.int16).astype(float); total = len(x) / 16000
        words = hear(x[int((total - 6.5) * 16000):].astype(np.int16).tobytes())
        said = " ".join(w for w, _, _ in words)
        closing = "follow" in said and "more" in said and "skin" in said
        f = 160; e = np.array([np.sqrt((x[k:k + f] ** 2).mean()) for k in range(0, len(x) - f, f)])
        loud = np.where(e > 0.25 * np.percentile(e, 95))[0][-1] * 0.01
        ok = abs(dur[0] - dur[1]) < 0.15 and closing and 1.2 <= total - loud <= 2.6 and dur[0] <= 30.05
        bad += not ok
        print(f"{'ok   ' if ok else 'CHECK'} {n:02d}: picture {dur[0]:.1f}s sound {dur[1]:.1f}s, voice ends {loud:.1f}s (pause {total - loud:.1f}s) | ending heard: {said}")
print("problems:", bad)
