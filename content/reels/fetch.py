"""Download finished Higgsfield results into a Reel working folder.

usage: fetch.py WORKDIR key=JOB_ID ...

A narration key is its number (e.g. 120); a picture key is "i" plus the
index used in the batch request (e.g. i7). A result's address contains the
second it was created, which the batch call does not return, so this probes
the seconds since the previous call until each file appears, then stamps the
time for the next wave. Run it once per wave, straight after submitting.
"""
import datetime, json, os, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor

D = sys.argv[1]; J = f"{D}/code/jobs.json"; T = f"{D}/code/t0"
BASE = "https://d8j0ntlcm91z4.cloudfront.net/user_3JaDIJ16sxNUSdti6htITmOVC6P/hf_"
jobs = json.load(open(J)) if os.path.exists(J) else {}
L = json.load(open(f"{D}/code/lines.json")); ids = [k for k in json.load(open(f"{D}/code/prompts.json")) if k != "_style"]
t0 = float(open(T).read()) if os.path.exists(T) else time.time() - 120
want = {}
for a in sys.argv[2:]:
    k, u = a.split("=")
    if k.startswith("i"): k = ids[int(k[1:])]
    assert k in L or k in ids, k
    want[k] = u
def probe(args):
    k, u, ts = args; url = f"{BASE}{ts}_{u}.{'wav' if k in L else 'png'}"
    r = subprocess.run(["curl", "-s", "-o", "/dev/null", "-I", "-w", "%{http_code}", "-m", "15", url], capture_output=True, text=True)
    return (k, url) if r.stdout.strip() == "200" else None
found, deadline, hi = {}, time.time() + 420, 20
with ThreadPoolExecutor(24) as ex:
    while len(found) < len(want) and time.time() < deadline:
        hi = max(hi, int(time.time() - t0) + 3)
        stamps = [datetime.datetime.fromtimestamp(t0 + s, datetime.timezone.utc).strftime("%Y%m%d_%H%M%S") for s in range(-6, hi)]
        for r in ex.map(probe, [(k, u, ts) for k, u in want.items() if k not in found for ts in stamps]):
            if r: found[r[0]] = r[1]
        if len(found) < len(want): time.sleep(6)
for k, url in found.items():
    p = f"{D}/{'a' if k in L else 'img'}/{k}.{'wav' if k in L else 'png'}"
    jobs[k] = {"job_id": want[k], "result_url": url}
    if not os.path.exists(p):
        r = subprocess.run(["curl", "-sSfL", "--retry", "3", "-o", p + ".part", url])
        if r.returncode == 0 and os.path.getsize(p + ".part") > 1000: os.replace(p + ".part", p)
        else: print("DOWNLOAD FAILED", k)
for k in want:
    if k not in found: jobs.setdefault(k, {"job_id": want[k], "result_url": None}); print("NOT FOUND (check the job with jobs_wait)", k, want[k])
json.dump(jobs, open(J, "w"), indent=1)
print(f"got {len(found)}/{len(want)}; narration {sum(os.path.exists(f'{D}/a/{k}.wav') for k in L)}/{len(L)}, "
      f"pictures {sum(os.path.exists(f'{D}/img/{k}.png') for k in ids)}/{len(ids)}")
open(T, "w").write(str(time.time()))
