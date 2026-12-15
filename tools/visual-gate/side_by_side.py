#!/usr/bin/env python3
"""The docs demo (left) beside the glass lab (right), in real time and four times slower.

  side_by_side.py <gate>/<slug> <out-prefix>

Reads the docs frames (ref/f0000.png…, one every 1/60 s of the page's frozen clock) and the
app frames (app/f0000.png…, taken at app.json's fps from a recording made `slow` times slower),
starts each half a second before its first touch, and writes <out-prefix>_side_by_side.mp4
(real time) and <out-prefix>_side_by_side_slow.mp4 (four times slower). Needs ffmpeg.
"""
import json
import os
import subprocess
import sys

folder, out = sys.argv[1], sys.argv[2]
meta = json.load(open(os.path.join(folder, "meta.json")))
app = json.load(open(os.path.join(folder, "app", "app.json")))
ref_frames = sorted(n for n in os.listdir(os.path.join(folder, "ref")) if n.startswith("f") and n.endswith(".png"))
app_frames = sorted(n for n in os.listdir(os.path.join(folder, "app")) if n.startswith("f") and n.endswith(".png"))
if not ref_frames or not app_frames or not meta.get("touches") or not app.get("touches"):
    print(f"{folder}: nothing to put side by side")
    sys.exit(0)

ref_fps = meta.get("fps", 60)
slow = app.get("slow", 4)
app_fps = app.get("fps", 30)
# App frames per second of real time: the recording ran `slow` times slower.
app_rate = app_fps * slow
lead = 0.5
first = lambda names: int(names[0][1:5])
ref_start = max(first(ref_frames), int(meta["touches"][0]["frame"] - lead * ref_fps))
# Where the clock the taps were timed on starts in the recording (0.8 s in older recordings).
app_start = max(first(app_frames), int((app.get("t0_in_recording", 0.8) + app.get("touches")[0].get("sent", app["touches"][0]["at"])) * app_fps - lead * app_rate))
# Best: where each side first moves, as compare.mjs found it (a touch's time says when the
# simulator's touch call returned, which can be seconds after the touch landed).
motion_file = os.path.join(folder, "motion.json")
if os.path.exists(motion_file):
    seen = json.load(open(motion_file))
    if seen.get("ref_first") and seen.get("app_first"):
        ref_start = max(first(ref_frames), int(seen["ref_first"] - lead * ref_fps))
        app_start = max(first(app_frames), int(seen["app_first"] - lead * app_rate))
ref_len = (first(ref_frames) + len(ref_frames) - ref_start) / ref_fps
app_len = (first(app_frames) + len(app_frames) - app_start) / app_rate
length = max(0.5, min(ref_len, app_len))
H = 480

for name, factor in (("side_by_side", 1), ("side_by_side_slow", 4)):
    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-framerate", str(ref_fps / factor), "-start_number", str(ref_start), "-i", os.path.join(folder, "ref", "f%04d.png"),
        "-framerate", str(app_rate / factor), "-start_number", str(app_start), "-i", os.path.join(folder, "app", "f%04d.png"),
        "-filter_complex",
        f"[0:v]scale=-2:{H},fps=60,setsar=1[a];[1:v]scale=-2:{H},fps=60,setsar=1[b];"
        f"[a][b]hstack=inputs=2,pad=iw+(mod(iw\\,2)):ih,format=yuv420p[v]",
        "-map", "[v]", "-t", f"{length * factor:.2f}",
        "-c:v", "libx264", "-crf", "20", "-movflags", "+faststart",
        f"{out}_{name}.mp4",
    ]
    r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    print(f"{out}_{name}.mp4: {'ok' if r.returncode == 0 else r.stdout[-400:]}")
