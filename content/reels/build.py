"""Build narrated tip Reels from a spec: pictures + motion graphics + voice + music.

usage: build.py WORKDIR [reel numbers...]
WORKDIR holds a/ (narration clips NS.wav, 99.wav closing line, music.mp3),
img/ (NK.png pictures), code/spec.json and out/.
"""
import glob, json, math, random, subprocess, sys, wave
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageEnhance

sys.path.insert(0, "/home/user/Autoupload")
from autoupload.card import _text, _length

D = sys.argv[1]
SPEC = sys.argv[2] if len(sys.argv) > 2 and sys.argv[2].endswith(".json") else "spec.json"
ONLY = [int(a) for a in sys.argv[2:] if a.isdigit()]
W, H, FPS = 1080, 1920, 30
NAVY, GOLD, CREAM, MUTED, DEEP, SOFT, WHITE = (15,42,74), (201,162,75), (246,243,236), (93,107,124), (166,124,26), (201,211,223), (255,255,255)
SR = 24000
MAX_LEN, PAUSE_AFTER, LEAD, GAP, GAP_END = 39.5, 1.7, 0.25, 0.14, 0.32   # up to 40 seconds when the content needs it

# ------------------------------------------------------------------ voice
def read(path):
    w = wave.open(path); sr, ch = w.getframerate(), w.getnchannels()
    x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float64)
    if ch > 1: x = x.reshape(-1, ch).mean(1)
    assert sr == SR, (path, sr)
    return x

def clean(x):
    """Speech only: drop stray bursts cut off at either end, cap long pauses, soft edges."""
    f = int(SR * 0.01)
    e = np.array([np.sqrt((x[i:i + f] ** 2).mean()) for i in range(0, len(x) - f, f)])
    on = e > 250
    segs, start = [], None
    for i, v in enumerate(list(on) + [False]):
        if v and start is None: start = i
        if not v and start is not None: segs.append([start, i]); start = None
    merged = []
    for s in segs:
        if merged and s[0] - merged[-1][1] < 12: merged[-1][1] = s[1]
        else: merged.append(s)
    merged = [s for s in merged if s[1] - s[0] >= 4]
    # a short burst separated by a long silence at the very end (or start) is a cut-off artefact
    while len(merged) > 1 and merged[-1][1] - merged[-1][0] < 40 and merged[-1][0] - merged[-2][1] >= 70: merged.pop()
    while len(merged) > 1 and merged[0][1] - merged[0][0] < 40 and merged[1][0] - merged[0][1] >= 70: merged.pop(0)
    # quiet consonants ("s", "ps", "f") sit far below the speech threshold: follow each
    # segment out until the sound has really died away, so no word loses its ending
    floor = max(12.0, float(np.percentile(e, 5)) * 2.5)
    for k, s in enumerate(merged):
        limit = merged[k + 1][0] - 3 if k + 1 < len(merged) else len(e)
        j, quiet = s[1], 0
        while j < min(limit, s[1] + 60) and quiet < 8:
            quiet = quiet + 1 if e[j] < floor else 0; j += 1
        s[1] = j
        lo = merged[k - 1][1] + 1 if k else 0
        j, quiet = s[0], 0
        while j > max(lo, s[0] - 20) and quiet < 4:
            j -= 1; quiet = quiet + 1 if e[j] < floor else 0
        s[0] = j
    out = []
    for k, (a, b) in enumerate(merged):
        s0, s1 = max(0, a * f - int(.02 * SR)), min(len(x), b * f + int(.04 * SR))
        if k + 1 < len(merged): s1 = min(s1, merged[k + 1][0] * f)
        seg = x[s0:s1].copy(); fi, fo = int(.008 * SR), int(.03 * SR)
        seg[:fi] *= np.linspace(0, 1, fi); seg[-fo:] *= np.linspace(1, 0, fo)
        out.append(seg)
        if k + 1 < len(merged):
            gap = (merged[k + 1][0] - b) * 0.01
            out.append(np.zeros(int(min(max(gap, 0.0), 0.12) * SR)))
    y = np.concatenate(out)
    f2 = int(SR * .03); ee = np.array([np.sqrt((y[i:i + f2] ** 2).mean()) for i in range(0, len(y) - f2, f2)])
    return y * (3000 / np.sqrt((ee[ee > 300] ** 2).mean()))

def tempo(y, factor):
    if abs(factor - 1) < 0.005: return y
    p = subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "s16le", "-ar", str(SR), "-ac", "1", "-i", "-", "-af", f"atempo={factor:.4f}",
                        "-f", "s16le", "-ar", str(SR), "-ac", "1", "-"], input=np.clip(y, -32767, 32767).astype(np.int16).tobytes(), capture_output=True, check=True)
    return np.frombuffer(p.stdout, dtype=np.int16).astype(np.float64)

def voice_track(n, count):
    clips = [clean(read(f"{D}/a/{n}{s}.wav")) for s in range(count)] + [clean(read(f"{D}/a/99.wav"))]
    def layout(cl):
        t, starts = LEAD, []
        for i, c in enumerate(cl):
            starts.append(t); t += len(c) / SR + (GAP_END if i == len(cl) - 2 else GAP)
        return starts, starts[-1] + len(cl[-1]) / SR
    starts, end = layout(clips)
    factor = min(1.10, max(1.0, (end - LEAD) / (MAX_LEN - PAUSE_AFTER - LEAD)))
    if factor > 1.0:
        clips = [tempo(c, factor) for c in clips]; starts, end = layout(clips)
    dur = max(20.0, round(end + PAUSE_AFTER, 2))
    track = np.zeros(int(dur * SR) + SR)
    for s, c in zip(starts, clips): track[int(s * SR):int(s * SR) + len(c)] += c
    path = f"{D}/out/voice{n}.wav"
    w = wave.open(path, "wb"); w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
    w.writeframes(np.clip(track[:int(dur * SR)], -32767, 32767).astype(np.int16).tobytes()); w.close()
    return path, starts, [len(c) / SR for c in clips], end, dur, factor

def music_lead(path):
    """Seconds of quiet intro to skip at the start of a music track."""
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", path, "-ac", "1", "-ar", "8000", "-f", "s16le", "-"], capture_output=True).stdout
    x = np.frombuffer(raw, dtype=np.int16).astype(np.float64); f = 800
    e = np.array([np.sqrt((x[i:i + f] ** 2).mean()) for i in range(0, len(x) - f, f)])
    loud = np.where(e > 0.35 * np.percentile(e, 80))[0]
    return max(0.0, loud[0] * 0.1 - 0.2)

# ------------------------------------------------------------------ drawing
ease = lambda p: 1 - (1 - min(1, max(0, p))) ** 3
def prog(t, a, d=0.4): return ease((t - a) / d)
smooth = lambda p: (lambda q: q * q * (3 - 2 * q))(min(1, max(0, p)))
def back(p):
    p = min(1, max(0, p)); c = 1.7; return 1 + (c + 1) * (p - 1) ** 3 + c * (p - 1) ** 2

def cover(im, w, h, zoom=1.0, cx=.5, cy=.5):
    s = max(w / im.width, h / im.height) * zoom; cw, ch = w / s, h / s
    x, y = (im.width - cw) * cx, (im.height - ch) * cy
    return im.resize((int(w), int(h)), Image.BILINEAR, box=(x, y, x + cw, y + ch))
def soft_bg(color, spots):
    im = Image.new("RGB", (W, H), color); d = ImageDraw.Draw(im)
    for x, y, r, c in spots: d.ellipse((x - r, y - r, x + r, y + r), fill=c)
    return im.filter(ImageFilter.GaussianBlur(170))
BG_CREAM = soft_bg(CREAM, [(160, 300, 340, (240, 226, 196)), (960, 1600, 400, (236, 224, 200)), (900, 260, 200, (252, 249, 243))])
GRAIN = Image.effect_noise((W // 2, H // 2), 26).resize((W, H)).convert("RGB"); GRAIN_A = Image.new("L", (W, H), 12)
NAVY_IMG = Image.new("RGB", (W, H), NAVY)
GRAD = Image.new("L", (1, H))
for y in range(H): GRAD.putpixel((0, y), int(min(1, max(0, (y - 560) / 820)) ** 0.7 * 244 + max(0, 1 - y / 430) * 130))
GRAD = GRAD.resize((W, H))
random.seed(7)
DOTS = [(random.random() * W, random.random() * H, random.choice([10, 14, 20, 28]), random.random() * 6.28, 18 + random.random() * 30) for _ in range(24)]
def sprite(r):
    s = Image.new("RGBA", (r * 4, r * 4), (0, 0, 0, 0)); ImageDraw.Draw(s).ellipse((r, r, r * 3, r * 3), fill=GOLD + (120,))
    return s.filter(ImageFilter.GaussianBlur(r * 0.35))
SPR = {r: sprite(r) for r in (10, 14, 20, 28)}
def bokeh(img, t):
    for x, y, r, ph, sp in DOTS:
        yy = (y - t * sp) % (H + 200) - 100; xx = x + math.sin(t * 0.5 + ph) * 30; s = SPR[r]
        img.paste(s, (int(xx - 2 * r), int(yy - 2 * r)), s)

def parts(text, base, hi):
    out, on = [], False
    for chunk in text.split("*"):
        if chunk: out.append((chunk, hi if on else base))
        on = not on
    return out
def plain(text): return text.replace("*", "")
def fit(d, text, size, maxw=920, weight="bold"):
    while _length(d, plain(text), weight, size) > maxw and size > 30: size -= 2
    return size
def wrap(d, text, size, maxw, weight):
    words, lines, cur = text.split(" "), [], ""
    for w_ in words:
        trial = (cur + " " + w_).strip()
        if cur and _length(d, trial, weight, size) > maxw: lines.append(cur); cur = w_
        else: cur = trial
    return lines + [cur]
def line(img, y, ps, size, a=1.0, dy=0, weight="bold", shadow=False):
    if a <= 0: return
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(layer)
    ws = [_length(d, s, weight, size) for s, _ in ps]; cx = (W - sum(ws)) / 2
    for (s, c), w_ in zip(ps, ws):
        if shadow: _text(d, (cx + 3, y + dy + 5), s, weight, size, (4, 16, 32, 180))
        _text(d, (cx, y + dy), s, weight, size, c + (255,)); cx += w_
    if a < 1: layer.putalpha(layer.getchannel("A").point(lambda v: int(v * a)))
    img.paste(layer, (0, 0), layer)
def pill(img, label, fg, bg):
    d = ImageDraw.Draw(img); lw = _length(d, label, "bold", 34); px = (W - lw) / 2 - 34
    d.rounded_rectangle((px, 236, px + lw + 68, 304), 34, fill=bg); _text(d, (W / 2, 282), label, "bold", 34, fg, "m")
MASKS = {}
def frame(img, box, rad, pic):
    x0, y0, x1, y1 = [int(v) for v in box]; key = (x1 - x0, y1 - y0)
    if key not in MASKS:
        m = Image.new("L", key, 0); ImageDraw.Draw(m).rounded_rectangle((0, 0, key[0] - 1, key[1] - 1), rad, fill=255)
        pad = 78; sh = Image.new("L", (key[0] + pad * 2, key[1] + pad * 2), 0)
        ImageDraw.Draw(sh).rounded_rectangle((pad, pad, pad + key[0], pad + key[1]), rad, fill=95)
        MASKS[key] = (m, sh.filter(ImageFilter.GaussianBlur(26)), pad)
    m, sh, pad = MASKS[key]
    img.paste(Image.new("RGB", sh.size, (60, 48, 20)), (x0 - pad, y0 - pad + 18), sh)
    img.paste(pic, (x0, y0), m); ImageDraw.Draw(img).rounded_rectangle((x0, y0, x1, y1), rad, outline=GOLD, width=5)

# ------------------------------------------------------------------ one reel
def build(spec):
    n = spec["n"]; items = spec["items"]
    vpath, st, ln, vend, DUR, factor = voice_track(n, len(spec["say"]))
    names = spec.get("pics") or [f"{n}{k}" for k in range(len(items) + 1)]
    pics = [Image.open(f"{D}/img/{p}.png").convert("RGB") for p in names]
    back_dark = Image.blend(ImageEnhance.Brightness(cover(pics[0], W, H, 1.15).filter(ImageFilter.GaussianBlur(26))).enhance(0.55), NAVY_IMG, 0.64)
    cuts = [0.0] + [s - 0.15 for s in st[1:-1]] + [st[-1] - 0.2, DUR]   # hook, items..., note, end
    probe = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    hook_size = min(fit(probe, l, 104) for l in spec["hook"])
    note_size = min(fit(probe, l, 96) for l in spec["note"])
    laid = []
    for head, sub in items:
        hs = 78
        while len(wrap(probe, head, hs, 900, "bold")) > 2: hs -= 4
        laid.append((wrap(probe, head, hs, 900, "bold"), hs, wrap(probe, sub, 46, 860, "regular")))

    def s_hook(t, T):
        img = cover(pics[0], W, H, 1.02 + 0.03 * t, .5, .4); img.paste(NAVY_IMG, (0, 0), GRAD)
        lh = hook_size * 1.2; y = 1330 - (len(spec["hook"]) - 1) * lh / 2
        for i, l in enumerate(spec["hook"]):
            a = prog(t, 0.12 + i * 0.22); line(img, y + i * lh, parts(l, CREAM, GOLD), hook_size, a, (1 - a) * 40, shadow=True)
        pill(img, spec["label"], NAVY, GOLD); return img
    def s_item(k):
        lines, hs, subs = laid[k]
        def fn(t, T):
            img = BG_CREAM.copy(); a0 = prog(t, 0.0, 0.45)
            pic = cover(pics[k + 1], 820, 700, 1.03 + 0.05 * t / max(T, 1), .5, .5)
            oy = (1 - a0) * 46; frame(img, (130, 350 + oy, 950, 1050 + oy), 56, pic)
            d = ImageDraw.Draw(img); b = back((t - 0.1) / 0.4) if t > 0.1 else 0; r = 62 * b
            if r > 2:
                d.ellipse((180 - r, 1050 - r, 180 + r, 1050 + r), fill=NAVY, outline=GOLD, width=5)
                if b > 0.85: _text(d, (180, 1050 + 28), str(k + 1), "bold", 76, GOLD, "m")
            y = 1210
            for i, l in enumerate(lines):
                a = prog(t, 0.2 + i * 0.12); line(img, y, [(l, NAVY)], hs, a, (1 - a) * 30); y += hs * 1.18
            y += 4
            for i, l in enumerate(subs):
                a = prog(t, 0.45 + i * 0.1); line(img, y, [(l, MUTED)], 46, a, (1 - a) * 24, weight="regular"); y += 60
            d = ImageDraw.Draw(img)
            for i in range(len(items)):
                x = W / 2 + (i - (len(items) - 1) / 2) * 56; on = i == k
                d.rounded_rectangle((x - (22 if on else 9), 1601, x + (22 if on else 9), 1619), 9, fill=GOLD if on else (216, 204, 178))
            pill(img, spec["label"], GOLD, NAVY); return img
        return fn
    def s_note(t, T):
        img = back_dark.copy(); bokeh(img, t + n)
        lh = note_size * 1.28; y = 1010 - (len(spec["note"]) - 1) * lh / 2
        for i, l in enumerate(spec["note"]):
            a = prog(t, 0.15 + i * 0.3); line(img, y + i * lh, parts(l, CREAM, GOLD), note_size, a, (1 - a) * 40, shadow=True)
        a = prog(t, 0.9); ImageDraw.Draw(img).rounded_rectangle((W / 2 - 150 * a, y + len(spec["note"]) * lh - 40, W / 2 + 150 * a, y + len(spec["note"]) * lh - 30), 5, fill=GOLD)
        pill(img, spec["label"], NAVY, GOLD); return img
    def s_end(t, T):
        img = back_dark.copy(); bokeh(img, t + 9); d = ImageDraw.Draw(img); cy = 760
        a = prog(t, 0.05, 0.5); rr = 96 * a
        d.ellipse((W/2 - rr, cy - rr, W/2 + rr, cy + rr), fill=NAVY, outline=GOLD, width=5)
        line(img, cy + 28, [("LB", GOLD)], 78, prog(t, 0.2))
        a = prog(t, 0.3); line(img, cy + 236, [("Follow for more", CREAM)], 92, a, (1 - a) * 30, shadow=True)
        a = prog(t, 0.45); line(img, cy + 346, [("skin tips", GOLD)], 92, a, (1 - a) * 30, shadow=True)
        a = prog(t, 0.6); ImageDraw.Draw(img).rectangle((W/2 - 60 * a, cy + 404, W/2 + 60 * a, cy + 409), fill=GOLD)
        a = prog(t, 0.8); line(img, cy + 490, [("Dr. Laxman Besra  |  Dermatologist", CREAM)], 44, a)
        line(img, cy + 552, [("Bhubaneswar  |  Baripada", SOFT)], 38, a, weight="regular")
        a = prog(t, 1.0); line(img, cy + 668, [("For general awareness. Consult a dermatologist", SOFT)], 28, a, weight="regular")
        line(img, cy + 708, [("for personal advice.", SOFT)], 28, a, weight="regular")
        return img
    scenes = [s_hook] + [s_item(k) for k in range(len(items))] + [s_note, s_end]
    XF = 0.32
    out = f"{D}/out/{n:02d}-{spec['slug']}.mp4"
    # rotate the background music so consecutive Reels never share a track
    tracks = sorted(glob.glob(f"{D}/a/music[0-9].mp3")) or [f"{D}/a/music.mp3"]
    music = tracks[(n * 3 + 1) % len(tracks)]; moff = music_lead(music)
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
        "-i", vpath, "-i", music, "-filter_complex",
        f"[1:a]aresample=48000,loudnorm=I=-15:TP=-1.5,aresample=48000,asplit[v][sc];[2:a]atrim=start={moff:.2f},asetpts=PTS-STARTPTS,aresample=48000,loudnorm=I=-26:TP=-3,aresample=48000,afade=t=in:d=0.4,afade=t=out:st={DUR-1.6}:d=1.6[m0];"
        f"[m0][sc]sidechaincompress=threshold=0.05:ratio=4:attack=40:release=400[m];[v][m]amix=inputs=2:duration=first:normalize=0,pan=stereo|c0=c0|c1=c0[a]",
        "-map", "0:v", "-map", "[a]", "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
        "-ar", "48000", "-movflags", "+faststart", "-t", f"{DUR:.2f}", out], stdin=subprocess.PIPE)
    marks = [1.6] + [(cuts[i] + cuts[i + 1]) / 2 + 0.3 for i in range(1, len(scenes) - 1)] + [DUR - 0.6]; stills = {}
    def render(k, t):
        img = scenes[k](t - cuts[k], cuts[k + 1] - cuts[k]); img.paste(GRAIN, (0, 0), GRAIN_A); return img
    for f in range(int(DUR * FPS)):
        t = f / FPS; k = max(i for i in range(len(scenes)) if t >= cuts[i])
        img = render(k, t)
        if k + 1 < len(scenes) and t > cuts[k + 1] - XF:
            img = Image.blend(img, render(k + 1, cuts[k + 1]), smooth((t - (cuts[k + 1] - XF)) / XF))
        d = ImageDraw.Draw(img); d.rectangle((0, 0, W, 10), fill=(30, 58, 92)); d.rectangle((0, 0, int(W * t / DUR), 10), fill=GOLD)
        ff.stdin.write(img.tobytes())
        for i, m in enumerate(marks):
            if abs(t - m) < 0.5 / FPS: stills[i] = img.copy()
    ff.stdin.close(); ff.wait()
    # the sound must run the full length: loudnorm changes the sample rate, and a mix at
    # the wrong rate once ended the audio three seconds early, cutting the closing line
    got = float(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=duration", "-of", "csv=p=0", out],
                               capture_output=True, text=True).stdout.strip())
    assert got >= DUR - 0.1, f"audio is {got:.2f}s but the video is {DUR:.2f}s"
    sheet = Image.new("RGB", (len(marks) * 270, 480))
    for i in sorted(stills): sheet.paste(stills[i].resize((270, 480)), (i * 270, 0))
    sheet.save(f"{D}/out/{n:02d}-frames.jpg", quality=88); stills[0].save(f"{D}/out/{n:02d}-cover.jpg", quality=90)
    words = sum(len(s.split()) for s in spec["say"]) + 5
    print(f"reel {n}: {DUR:.1f}s, voice ends {vend:.1f}s (pause {DUR - vend:.1f}s), tempo x{factor:.2f}, {words} words, "
          f"clips {[round(x, 1) for x in ln]}", flush=True)

for spec in json.load(open(f"{D}/code/{SPEC}")):
    if not ONLY or spec["n"] in ONLY: build(spec)
