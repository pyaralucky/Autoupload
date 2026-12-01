"""Give each queued Reel one of several music tracks. Picture and voice are untouched."""
import glob, json, os, shutil, subprocess, sys
import numpy as np
D = sys.argv[1]; Q = "queue"
TRACKS = sorted(glob.glob(f"{D}/a/music[0-9].mp3"))
def lead(path):  # skip a quiet intro
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", path, "-ac", "1", "-ar", "8000", "-f", "s16le", "-"], capture_output=True).stdout
    x = np.frombuffer(raw, dtype=np.int16).astype(float); f = 800
    e = np.array([np.sqrt((x[i:i + f] ** 2).mean()) for i in range(0, len(x) - f, f)])
    loud = np.where(e > 0.35 * np.percentile(e, 80))[0]
    return max(0.0, loud[0] * 0.1 - 0.2)
OFF = [lead(t) for t in TRACKS]
print("tracks", len(TRACKS), "intro skipped (s):", [round(o, 1) for o in OFF])
specs = [s for f in ("spec.json", "spec2.json", "spec3.json") for s in json.load(open(f"{D}/code/{f}"))]
done = 0
for s in specs:
    n = s["n"]; hits = glob.glob(f"{Q}/*-reel-{s['slug']}.mp4")
    if not hits: print("not queued:", n, s["slug"]); continue
    src = hits[0]; k = (n * 3 + 1) % len(TRACKS)          # neighbours always differ
    DUR = float(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=duration", "-of", "csv=p=0", src], capture_output=True, text=True).stdout)
    out = f"{D}/out/{n:02d}-{s['slug']}.mp4"; tmp = out + ".tmp.mp4"
    fc = (f"[1:a]aresample=48000,loudnorm=I=-15:TP=-1.5,aresample=48000,asplit[v][sc];"
          f"[2:a]atrim=start={OFF[k]:.2f},asetpts=PTS-STARTPTS,aresample=48000,loudnorm=I=-26:TP=-3,aresample=48000,afade=t=in:d=0.4,afade=t=out:st={DUR - 1.6:.2f}:d=1.6[m0];"
          f"[m0][sc]sidechaincompress=threshold=0.05:ratio=4:attack=40:release=400[m];[v][m]amix=inputs=2:duration=first:normalize=0,pan=stereo|c0=c0|c1=c0[a]")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", src, "-i", f"{D}/out/voice{n}.wav", "-i", TRACKS[k], "-filter_complex", fc,
                    "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", "-t", f"{DUR:.2f}", tmp], check=True)
    got = [float(v) for v in subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=duration", "-of", "csv=p=0", tmp], capture_output=True, text=True).stdout.split()]
    assert abs(got[0] - got[1]) < 0.15 and abs(got[0] - DUR) < 0.1, (n, got, DUR)
    os.replace(tmp, out); shutil.copy(out, src); done += 1
    s["_track"] = k
print("remixed", done, "| tracks used:", [sum(1 for s in specs if s.get("_track") == i) for i in range(len(TRACKS))])
