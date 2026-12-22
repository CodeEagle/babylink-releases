#!/usr/bin/env python3
"""Measure how evenly a scroll recording moves, frame by frame.

Usage: scroll_judder.py CLIP.mp4 OUT.json

It reads the middle band of each frame (where list content scrolls), finds the
vertical shift between each frame and the one before it, and reports:

- shifts: the per-frame shift in recording pixels, with its time
- stalls: frames that did not move between two frames that did (a repeated
  frame inside a fling reads as a hitch)
- doubles: frames that moved about twice as far as both neighbours
- evenness: mean |v[i] - v[i-1]| / mean |v| over the moving frames (0 is a
  perfectly even fling; a 0/2 tick pattern reads near 1)

Needs ffmpeg and numpy.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys

import numpy as np

BAND_W = 64  # columns kept after scaling the band down
MAX_SHIFT = 140  # recording pixels per frame searched each way (after halving)


def frames(path: str) -> tuple[list[float], np.ndarray]:
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
         "-of", "csv=p=0", path], capture_output=True, text=True, check=True).stdout.strip()
    w, h = (int(v) for v in probe.split(",")[:2])
    # Middle 40% of the width, rows 18%..82% (below the header, above the tab bar).
    cw, ch = int(w * 0.4) // 2 * 2, int(h * 0.64) // 2 * 2
    cx, cy = int(w * 0.3), int(h * 0.18)
    oh = ch // 2
    vf = f"crop={cw}:{ch}:{cx}:{cy},scale={BAND_W}:{oh}:flags=area,format=gray,showinfo"
    run = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostats", "-i", path, "-vf", vf, "-fps_mode", "passthrough",
         "-f", "rawvideo", "-"], capture_output=True, check=True)
    times = [float(t) for t in re.findall(rb"pts_time:([0-9.]+)", run.stderr)]
    data = np.frombuffer(run.stdout, dtype=np.uint8)
    n = data.size // (BAND_W * oh)
    return times[:n], data[: n * BAND_W * oh].reshape(n, oh, BAND_W).astype(np.float32)


def shift_between(a: np.ndarray, b: np.ndarray) -> tuple[int, float]:
    """Vertical shift s so that b[y] ~ a[y + s] (content moving up gives s > 0)."""
    best, best_err = 0, float("inf")
    h = a.shape[0]
    for s in range(-MAX_SHIFT, MAX_SHIFT + 1):
        if abs(s) > h // 3:
            continue
        if s >= 0:
            err = float(np.mean(np.abs(a[s:] - b[: h - s])))
        else:
            err = float(np.mean(np.abs(a[: h + s] - b[-s:])))
        if err < best_err:
            best, best_err = s, err
    return best, best_err


def main() -> int:
    clip, out = sys.argv[1], sys.argv[2]
    times, fr = frames(clip)
    rows = []
    for i in range(1, len(fr)):
        if float(np.mean(np.abs(fr[i] - fr[i - 1]))) < 0.15:
            rows.append({"t": round(times[i], 4), "shift": 0, "same": True})
            continue
        s, err = shift_between(fr[i - 1], fr[i])
        rows.append({"t": round(times[i], 4), "shift": s * 2, "err": round(err, 2)})
    moving = [i for i, r in enumerate(rows) if r["shift"] != 0]
    stalls = []
    doubles = []
    if moving:
        first, last = moving[0], moving[-1]
        for i in range(first + 1, last):
            if rows[i]["shift"] == 0 and rows[i - 1]["shift"] != 0 and rows[i + 1]["shift"] != 0:
                stalls.append(rows[i]["t"])
        for i in range(first + 1, last):
            a, b, c = (abs(rows[j]["shift"]) for j in (i - 1, i, i + 1))
            if a > 2 and c > 2 and b > 1.7 * a and b > 1.7 * c:
                doubles.append(rows[i]["t"])
    span = rows[moving[0]: moving[-1] + 1] if moving else []
    v = np.array([abs(r["shift"]) for r in span], dtype=np.float32)
    evenness = float(np.mean(np.abs(np.diff(v))) / max(1e-6, float(np.mean(v)))) if v.size > 2 else 0.0
    report = {
        "clip": clip.rsplit("/", 1)[-1],
        "frames": len(fr),
        "moving_frames": len(moving),
        "stalls": stalls,
        "doubles": doubles,
        "evenness": round(evenness, 3),
        "shifts": rows,
    }
    with open(out, "w") as f:
        json.dump(report, f, indent=1)
    print(f"{report['clip']}: {len(moving)} moving frames, {len(stalls)} stalls, "
          f"{len(doubles)} doubles, evenness {report['evenness']}")
    print("shifts:", " ".join(str(r["shift"]) for r in span))
    return 0


if __name__ == "__main__":
    sys.exit(main())
