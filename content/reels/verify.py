"""Check narration completeness.

verify.py WORKDIR SPEC clips   - each raw sentence clip against its text
verify.py WORKDIR SPEC videos  - each finished video against its clean voice track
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
        # compare the finished video with its clean voice track: same length, the voice
        # is intact to its last word, the closing line is there and a pause follows
        p = f"{D}/out/{n:02d}-{r['slug']}.mp4"
        dur = [float(v) for v in subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=duration", "-of", "csv=p=0", p], capture_output=True, text=True).stdout.split()]
        band = lambda path: np.frombuffer(subprocess.run(["ffmpeg", "-loglevel", "error", "-i", path, "-ac", "1", "-ar", "16000", "-af", "highpass=f=300,lowpass=f=3400", "-f", "s16le", "-"], capture_output=True).stdout, dtype=np.int16).astype(float)
        v, m = band(f"{D}/out/voice{n}.wav"), band(p); L = min(len(v), len(m)); fr = 1600
        ev = np.array([np.sqrt((v[i:i + fr] ** 2).mean()) for i in range(0, L - fr, fr)]); em = np.array([np.sqrt((m[i:i + fr] ** 2).mean()) for i in range(0, L - fr, fr)])
        last = np.where(ev > 0.1 * ev.max())[0][-1]; seg = slice(max(0, last - 20), last + 1)
        match = np.corrcoef(ev[seg], em[seg])[0, 1]; pause = len(v) / 16000 - (last + 1) * 0.1
        raw = pcm(f"{D}/out/voice{n}.wav"); said = " ".join(w for w, _, _ in hear(raw[-int(5.5 * 16000) * 2:]))
        closing = "for more skin" in said
        ok = abs(dur[0] - dur[1]) < 0.15 and match > 0.8 and 1.4 <= pause <= 2.6 and closing and dur[0] <= 40.05
        bad += not ok
        print(f"{'ok   ' if ok else 'CHECK'} {n:02d}: picture {dur[0]:.1f}s sound {dur[1]:.1f}s, voice match {match:.2f}, pause after voice {pause:.1f}s, closing line {'heard' if closing else 'NOT HEARD'}")
print("problems:", bad)
