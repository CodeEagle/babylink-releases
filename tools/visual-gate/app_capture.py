#!/usr/bin/env python3
"""Records BabyLink's glass lab doing what docs_capture.mjs recorded on the docs.

    python3 app_capture.py --gate <folder> --device <simulator udid> [--slow 4]

For each <gate>/<slug>/meta.json it opens babylink://app/scene/glass_lab?demo=<slug>&w=&h=,
which shows that one demo on a stage of the docs' size in the middle of the screen, and keeps

    app/rest.png    the stage with a margin around it, at rest, at 1.5x
    app/fNNNN.png   the same box through the motion, 30 frames a second of a screen recording,
                    at 0.75x, made by the same touches at the same places on the stage, with the
                    waits stretched by --slow (the app's glass springs run that much slower too)
    app/app.json    the margin, the slow factor and the frame rate, for compare.mjs

The margin (24 pt a side) lets compare.mjs find where the stage really is.
Needs axe (taps and drags) and ffmpeg.
"""
import argparse, json, os, subprocess, sys, threading, time

ap = argparse.ArgumentParser()
ap.add_argument("--gate", required=True)
ap.add_argument("--device", required=True)
ap.add_argument("--slow", type=float, default=4.0)
ap.add_argument("--margin", type=int, default=24)
ap.add_argument("--fps", type=int, default=30)
ap.add_argument("--demos", default="")
a = ap.parse_args()
DPR = 3


def run(*cmd, check=False, quiet=True):
    r = subprocess.run(cmd, stdout=subprocess.PIPE if quiet else None, stderr=subprocess.STDOUT if quiet else None, text=True)
    if check and r.returncode:
        raise SystemExit(f"{' '.join(cmd)} failed: {r.stdout}")
    return r


def touch(*cmd):
    """axe sometimes refuses a touch at once (its HID link is still busy): try twice more."""
    r = run(*cmd)
    for _ in range(2):
        if r.returncode == 0:
            break
        print(f"axe {cmd[1]} failed ({r.returncode}): {(r.stdout or '').strip()[-300:]}", flush=True)
        time.sleep(0.3)
        r = run(*cmd)
    return r


def screenshot(path):
    run("xcrun", "simctl", "io", a.device, "screenshot", path, check=True)


def size_of(png):
    out = run("sips", "-g", "pixelWidth", "-g", "pixelHeight", png).stdout
    w = int(out.split("pixelWidth:")[1].split()[0])
    h = int(out.split("pixelHeight:")[1].split()[0])
    return w, h


def crop_filter(box, screen, out_scale):
    """Crop `box` (screenshot px) out of any picture of the screen (a video can be smaller than a
    screenshot), and scale it to `out_scale` px a point."""
    x, y, w, h = box
    sw, sh = screen
    ow, oh = round(w / DPR * out_scale), round(h / DPR * out_scale)
    return f"crop=iw*{w / sw:.6f}:ih*{h / sh:.6f}:iw*{x / sw:.6f}:ih*{y / sh:.6f},scale={ow}:{oh}:flags=area"


slugs = sorted(d for d in os.listdir(a.gate) if os.path.isfile(os.path.join(a.gate, d, "meta.json")))
if a.demos:
    keep = set(a.demos.replace(",", " ").split())
    slugs = [s for s in slugs if s in keep]

for slug in slugs:
    folder = os.path.join(a.gate, slug)
    meta = json.load(open(os.path.join(folder, "meta.json")))
    if "stage" not in meta:
        print(f"== {slug}: no docs recording ({meta.get('error', 'no stage')}), skipped", flush=True)
        continue
    w, h = meta["stage"]["w"], meta["stage"]["h"]
    app_dir = os.path.join(folder, "app")
    os.makedirs(app_dir, exist_ok=True)
    url = f"babylink://app/scene/glass_lab?demo={slug}&w={w}&h={h}&slow={a.slow:g}&theme={meta.get('scheme', 'light')}"
    print(f"== {slug}: {url}", flush=True)
    run("xcrun", "simctl", "openurl", a.device, url, check=True)
    time.sleep(6)
    screen = os.path.join(app_dir, "screen.png")
    screenshot(screen)
    sw, sh = size_of(screen)
    vw, vh = sw / DPR, sh / DPR
    left, top = (vw - w) / 2, (vh - h) / 2
    m = a.margin
    box = (round((left - m) * DPR), round((top - m) * DPR), (w + 2 * m) * DPR, (h + 2 * m) * DPR)
    run("ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", screen, "-vf", crop_filter(box, (sw, sh), 1.5), os.path.join(app_dir, "rest.png"), check=True)
    run("ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", screen, "-vf", "scale=iw/2:ih/2:flags=area", os.path.join(app_dir, "screen_half.png"))
    os.remove(screen)
    info = {"margin": m, "slow": a.slow, "fps": a.fps, "viewport": [vw, vh], "stage_left": left, "stage_top": top, "url": url, "touches": []}

    touches = meta.get("touches", [])
    if touches:
        for old in os.listdir(app_dir):
            if old.startswith("f") and old.endswith(".png"):
                os.remove(os.path.join(app_dir, old))
        video = os.path.join(app_dir, "motion.mp4")
        log = open(os.path.join(app_dir, "rec.log"), "w")
        rec = subprocess.Popen(["xcrun", "simctl", "io", a.device, "recordVideo", "--codec=h264", "--force", video], stdout=log, stderr=subprocess.STDOUT)
        for _ in range(60):
            if "Recording started" in open(log.name).read():
                break
            time.sleep(0.2)
        time.sleep(0.8)
        pt = lambda f: (round(left + f[0] * w), round(top + f[1] * h))
        t0 = time.monotonic()
        first = touches[0]["frame"]
        fps = meta.get("fps", 60)
        for t in touches:
            due = (t["frame"] - first) / fps * a.slow
            wait = due - (time.monotonic() - t0)
            if wait > 0:
                time.sleep(wait)
            if t["kind"] == "tap":
                x, y = pt(t["at"])
                r = touch("axe", "tap", "-x", str(x), "-y", str(y), "--udid", a.device)
                info["touches"].append({"tap": [x, y], "at": round(time.monotonic() - t0, 2), "ok": r.returncode == 0})
            elif t["kind"] == "drag":
                (x0, y0), (x1, y1) = pt(t["from"]), pt(t["to"])
                dur = max(0.2, t["frames"] / fps * a.slow)
                r = touch("axe", "swipe", "--start-x", str(x0), "--start-y", str(y0), "--end-x", str(x1), "--end-y", str(y1), "--duration", f"{dur:.2f}", "--delta", "4", "--udid", a.device)
                info["touches"].append({"drag": [x0, y0, x1, y1], "at": round(time.monotonic() - t0, 2), "ok": r.returncode == 0})
        time.sleep(meta.get("after", 1500) / 1000 * a.slow + 1.0)
        rec.send_signal(2)
        for _ in range(150):
            if rec.poll() is not None:
                break
            time.sleep(0.2)
        if rec.poll() is None:
            print(f"::warning::{slug}: recorder did not stop; killed", flush=True)
            rec.kill()
        rec.wait()
        log.close()
        r = run("ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", video, "-vf", f"fps={a.fps}," + crop_filter(box, (sw, sh), 0.75), os.path.join(app_dir, "f%04d.png"))
        if r.returncode:
            print(f"::warning::{slug}: no frames from the recording: {r.stdout[-300:]}", flush=True)
        info["frames"] = len([n for n in os.listdir(app_dir) if n.startswith("f") and n.endswith(".png")])
    json.dump(info, open(os.path.join(app_dir, "app.json"), "w"), indent=2)
    print(f"{slug}: stage {w}x{h} at ({left:.1f}, {top:.1f}) pt, {info.get('frames', 0)} frames, touches {info['touches']}", flush=True)
