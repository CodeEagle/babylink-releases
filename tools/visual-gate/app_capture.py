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
import argparse, glob, json, os, re, subprocess, sys, threading, time

ap = argparse.ArgumentParser()
ap.add_argument("--gate", required=True)
ap.add_argument("--device", required=True)
ap.add_argument("--slow", type=float, default=4.0)
ap.add_argument("--margin", type=int, default=24)
ap.add_argument("--fps", type=int, default=30)
ap.add_argument("--demos", default="")
ap.add_argument("--perf", default="", help="a demo slug whose glass to keep moving while frame times are read, once with the reference shader as it is (fast=0) and once with the faster path (fast=1)")
ap.add_argument("--perf-seconds", type=float, default=12.0)
ap.add_argument("--budget", type=float, default=45, help="minutes after which no new demo is started")
ap.add_argument("--trace-hz", type=int, default=0, help="with 60 or 120: the glass lab steps its motion 1/hz s a frame and records the values its glass is drawn with (app/trace.jsonl), for trace_compare.py")
ap.add_argument("--bundle-id", default=os.environ.get("BUNDLE_ID", ""), help="the app's bundle id, to read the trace from its container")
a = ap.parse_args()
DPR = 3


def run(*cmd, check=False, quiet=True, timeout=60):
    # A touch or a screenshot that hangs (axe has held a run up for half an hour) counts as failed.
    try:
        r = subprocess.run(cmd, stdout=subprocess.PIPE if quiet else None, stderr=subprocess.STDOUT if quiet else None, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        print(f"{' '.join(cmd[:2])} took over {timeout} s, stopped", flush=True)
        r = subprocess.CompletedProcess(cmd, 124, stdout=f"timed out after {timeout} s")
        if check:
            raise SystemExit(f"{' '.join(cmd)} timed out")
    if check and r.returncode:
        raise SystemExit(f"{' '.join(cmd)} failed: {r.stdout}")
    return r


def open_url(url, tries=4):
    """A slow simulator can take over a minute to answer openurl, so try a few times."""
    for k in range(tries):
        r = run("xcrun", "simctl", "openurl", a.device, url, timeout=120)
        if r.returncode == 0:
            return
        print(f"openurl failed (try {k + 1}): {(r.stdout or '').strip()[-200:]}", flush=True)
        time.sleep(15)
    raise SystemExit(f"openurl {url} failed {tries} times")


def unquarantine():
    """After repeated refusals axe stops sending input until its quarantine marker is deleted."""
    for f in glob.glob(os.path.join(os.environ.get("TMPDIR", "/tmp"), "axe-hid-*", "*.quarantine.json")):
        try:
            os.remove(f)
            print(f"removed axe quarantine marker {os.path.basename(f)}", flush=True)
        except OSError:
            pass


def touch(*cmd, tries=3, pause=0.3):
    """axe sometimes refuses a touch at once (its HID link is still busy): try again."""
    unquarantine()
    r = run(*cmd)
    for _ in range(tries - 1):
        if r.returncode == 0:
            break
        print(f"axe {cmd[1]} failed ({r.returncode}): {(r.stdout or '').strip()[-300:]}", flush=True)
        time.sleep(pause)
        unquarantine()
        r = run(*cmd)
    return r


def tap_any(x, y):
    """A tap, as `axe tap` or else as `axe touch --down --up` (another way into the simulator's
    HID), alternating up to six times: either is sometimes refused for a while."""
    ways = [("axe", "tap", "-x", str(x), "-y", str(y), "--udid", a.device),
            ("axe", "touch", "-x", str(x), "-y", str(y), "--down", "--up", "--delay", "0.05", "--udid", a.device)]
    r = None
    lost = 0
    for i in range(10):
        r = touch(*ways[i % 2], tries=1)
        if r.returncode == 0:
            return r
        out = (r.stdout or "").strip()
        # "Input stopped. Some input may have been sent; it was not repeated": the touch may well
        # have landed, and a second one would press the control again (a switch back off, a
        # second toast), so count it as sent.
        if "may have been sent" in out:
            print(f"axe {ways[i % 2][1]} stopped part way; counted as sent, not repeated", flush=True)
            return subprocess.CompletedProcess(r.args, 0, stdout=out)
        print(f"axe {ways[i % 2][1]} refused ({i + 1}/10): {out[-200:]}", flush=True)
        # Run 94: once axe "could not establish simulator input" it never came back in that demo,
        # and ten refusals of ~40 s each cost seven minutes per touch: stop after four in a row.
        lost = lost + 1 if "could not establish" in out else 0
        if lost >= 4:
            print("axe has no simulator input; this touch is given up", flush=True)
            break
        time.sleep(0.5 + 0.15 * i)
    return r


# The status bar's height (pt) on the simulators the gate runs on, by screen size.
SAFE_TOP = {(402, 874): 62, (440, 956): 62, (393, 852): 59, (430, 932): 59, (390, 844): 47, (428, 926): 47}

warmed = False


def warm_up(x, y):
    """The first touches after the simulator boots are often refused while axe finds its display:
    tap the page's empty edge until one goes through, before any recording starts."""
    global warmed
    # Before every demo, not only the first: after the app opens a new URL the first touches are
    # refused again, and each refusal held the recorded touches up by seconds.
    r = touch("axe", "tap", "-x", str(x), "-y", str(y), "--udid", a.device, tries=8 if not warmed else 5, pause=1.5)
    warmed = warmed or r.returncode == 0
    print(f"axe warm-up tap {'went through' if r.returncode == 0 else 'was refused every time'}", flush=True)
    return r.returncode == 0


def reboot(url):
    """axe can lose the simulator's input for good ("could not establish simulator input"), and
    every demo after it then records no touch: boot the simulator again and open the demo."""
    print("axe lost the simulator's input: booting the simulator again", flush=True)
    run("xcrun", "simctl", "shutdown", a.device, timeout=120)
    run("xcrun", "simctl", "boot", a.device, timeout=180)
    run("xcrun", "simctl", "bootstatus", a.device, "-b", timeout=300)
    time.sleep(5)
    open_url(url)
    time.sleep(10)


def screenshot(path, tries=3):
    # simctl io can hang on a busy runner (run 68 lost six demos to one 60 s hang): give it longer and retry.
    for n in range(tries):
        r = run("xcrun", "simctl", "io", a.device, "screenshot", path, timeout=120)
        if r.returncode == 0 and os.path.exists(path):
            return
        print(f"screenshot failed ({n + 1}/{tries})", flush=True)
        time.sleep(10)
    raise SystemExit(f"screenshot {path} failed {tries} times")


def size_of(png):
    out = run("sips", "-g", "pixelWidth", "-g", "pixelHeight", png).stdout
    w = int(out.split("pixelWidth:")[1].split()[0])
    h = int(out.split("pixelHeight:")[1].split()[0])
    return w, h


# BabyLink lays the app out on a 375 pt phone and scales that to the screen's width
# (main.dart, phoneReferenceWidth), so one guest point, which the docs' CSS px map to, is
# K screen points. The stage is cut at K times its size and scaled back to the docs' size.
GUEST_WIDTH = 375.0
K = 1.0


def crop_filter(box, screen, out_scale):
    """Crop `box` (screenshot px) out of any picture of the screen (a video can be smaller than a
    screenshot), and scale it to `out_scale` px a guest point."""
    x, y, w, h = box
    sw, sh = screen
    ow, oh = round(w / DPR / K * out_scale), round(h / DPR / K * out_scale)
    return f"crop=iw*{w / sw:.6f}:ih*{h / sh:.6f}:iw*{x / sw:.6f}:ih*{y / sh:.6f},scale={ow}:{oh}:flags=area"


slugs = sorted(d for d in os.listdir(a.gate) if os.path.isfile(os.path.join(a.gate, d, "meta.json")))
if a.demos:
    # In the order the gate names them, so the demos asked for first are recorded first when the
    # simulator is slow and the budget runs out.
    order = a.demos.replace(",", " ").split()
    slugs = [s for s in order if s in slugs]

def trace_file():
    """The glass trace the app writes (pocket_view's glass_engine.dart): glass_trace.jsonl in its tmp folder."""
    if not a.bundle_id:
        return None
    r = run("xcrun", "simctl", "get_app_container", a.device, a.bundle_id, "data", timeout=60)
    path = (r.stdout or "").strip().splitlines()[-1] if r.returncode == 0 and r.stdout else ""
    return os.path.join(path, "tmp", "glass_trace.jsonl") if path else None


def clear_trace():
    f = trace_file()
    if f and os.path.exists(f):
        os.remove(f)


def take_trace(dest):
    """Move the app's trace for this demo to `dest`; the number of lines it held."""
    f = trace_file()
    if not f or not os.path.exists(f):
        print(f"::warning::no glass trace from the app ({f})", flush=True)
        return 0
    data = open(f).read()
    open(dest, "w").write(data)
    os.remove(f)
    return data.count("\n")


def capture_one(slug):
    global K  # crop_filter reads the screen's scale
    folder = os.path.join(a.gate, slug)
    meta = json.load(open(os.path.join(folder, "meta.json")))
    if "stage" not in meta:
        print(f"== {slug}: no docs recording ({meta.get('error', 'no stage')}), skipped", flush=True)
        return
    w, h = meta["stage"]["w"], meta["stage"]["h"]
    band = meta.get("band")
    # A band of the screen: the demo's stage is the docs hero's size, in the middle of the screen.
    sw_, sh_ = (meta["hero"]["w"], meta["hero"]["h"]) if band else (w, h)
    app_dir = os.path.join(folder, "app")
    os.makedirs(app_dir, exist_ok=True)
    # How far the docs page's middle is below the stage's middle: a pane the docs centre on the
    # page (a dialog) lies there, so the lab centres it there too.
    vy = round(meta["viewport"]["h"] / 2 - (meta["stage"]["y"] + meta["stage"]["h"] / 2)) if not band and "y" in meta["stage"] else 0
    # A band demo's stage sits where the docs hero sat on the docs screen (its touches are in
    # screen space), this far below the screen's middle.
    # (In guest pt: the app lays a GUEST_WIDTH pt page across the screen.)
    sy = round((meta["hero"]["y"] + meta["hero"]["h"] / 2 - meta["viewport"]["h"] / 2) * GUEST_WIDTH / meta["viewport"]["w"]) if band and "y" in meta["hero"] else 0
    url = f"babylink://app/scene/glass_lab?demo={slug}&w={sw_}&h={sh_}&slow={a.slow:g}&theme={meta.get('scheme', 'light')}&fast=1&vy={vy}&sy={sy}"
    if a.trace_hz:
        url += f"&trace=1&hz={a.trace_hz}"
        clear_trace()
    print(f"== {slug}: {url}", flush=True)
    # The app's frame log is read back from here once the demo has recorded (from the demo's own
    # opening, its warm-ups included; a live stream started minutes late on a busy runner).
    frames_from = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() - 2))
    open_url(url)
    time.sleep(6)
    screen = os.path.join(app_dir, "screen.png")
    screenshot(screen)
    sw, sh = size_of(screen)
    vw, vh = sw / DPR, sh / DPR
    K = vw / GUEST_WIDTH
    left, top = (vw - w * K) / 2, (vh - h * K) / 2
    # The margin has to stay on the screen: a 334 pt stage leaves 20 guest pt a side on a 375 pt phone.
    m = max(0, min(a.margin, int((GUEST_WIDTH - w) / 2) - 1, int((vh / K - h) / 2) - 1))
    if band:
        # At the top end of the screen, as on the docs (no margin: the band is cut at the screen's edges).
        # Cut from the safe area's top edge down: the app keeps its toasts below the status bar,
        # where the docs page, which has none, puts them at the screen's top.
        left, top, m = vw - w * K, float(SAFE_TOP.get((round(vw), round(vh)), 0)), 0
        print(f"{slug}: band cut from {top:g} pt (the safe area's top)", flush=True)
    box = (round((left - m * K) * DPR), round((top - m * K) * DPR), round((w + 2 * m) * K * DPR), round((h + 2 * m) * K * DPR))
    run("ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", screen, "-vf", crop_filter(box, (sw, sh), 1.5), os.path.join(app_dir, "rest.png"), check=True)
    run("ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", screen, "-vf", "scale=iw/2:ih/2:flags=area", os.path.join(app_dir, "screen_half.png"))
    os.remove(screen)
    info = {"margin": m, "scale": round(K, 4), "slow": a.slow, "fps": a.fps, "viewport": [vw, vh], "stage_left": left, "stage_top": top, "url": url, "touches": []}

    touches = meta.get("touches", [])
    if touches:
        if not warm_up(8, round(vh / 2)):
            reboot(url)
            if not warm_up(8, round(vh / 2)):
                # Run 94 spent 25 minutes a demo sending touches nobody received: with no input
                # after a fresh boot, record no motion for this demo and keep the time for the next.
                print(f"::warning::{slug}: the simulator takes no touches even after a fresh boot; motion skipped", flush=True)
                info["input_lost"] = True
                json.dump(info, open(os.path.join(app_dir, "app.json"), "w"), indent=2)
                return
        time.sleep(1.5)
        for old in os.listdir(app_dir):
            if old.startswith("f") and old.endswith(".png"):
                os.remove(os.path.join(app_dir, old))
        video = os.path.join(app_dir, "motion.mp4")
        # The app's long frames while it records (`[frames] long ...`, main.dart), with the host
        # clock, to tell a stall in the recording apart: the app's own work or the GPU's.
        log = open(os.path.join(app_dir, "rec.log"), "w")
        rec = subprocess.Popen(["xcrun", "simctl", "io", a.device, "recordVideo", "--codec=h264", "--force", video], stdout=log, stderr=subprocess.STDOUT)
        for _ in range(60):
            if "Recording started" in open(log.name).read():
                break
            time.sleep(0.2)
        rec_started = time.monotonic()
        info["rec_started_wall"] = time.strftime("%H:%M:%S", time.localtime()) + f"{time.time() % 1:.3f}"[1:]
        time.sleep(0.8)
        # Touches that went through before the recorder started are often refused once it runs:
        # tap the page's empty edge again until one goes through while it records.
        warm_up(8, round(vh / 2))
        time.sleep(0.5)
        if meta.get("touch_space") == "screen":
            pt = lambda f: (round(f[0] * vw), round(f[1] * vh))
        else:
            pt = lambda f: (round(left + f[0] * w * K), round(top + f[1] * h * K))
        t0 = time.monotonic()
        # Where the touches' clock starts in the recording (side_by_side.py lines the halves up by it).
        info["t0_in_recording"] = round(t0 - rec_started, 2)
        first = touches[0]["frame"]
        fps = meta.get("fps", 60)
        for t in touches:
            due = (t["frame"] - first) / fps * a.slow
            wait = due - (time.monotonic() - t0)
            if wait > 0:
                time.sleep(wait)
            if t["kind"] == "tap":
                x, y = pt(t["at"])
                # When the touch was sent ("sent") and when the touch call returned ("at"): axe can
                # take seconds to return, so the touch lands somewhere between the two.
                sent = round(time.monotonic() - t0, 2)
                r = tap_any(x, y)
                info["touches"].append({"tap": [x, y], "sent": sent, "at": round(time.monotonic() - t0, 2), "ok": r.returncode == 0})
            elif t["kind"] == "drag":
                (x0, y0), (x1, y1) = pt(t["from"]), pt(t["to"])
                dur = max(0.2, t["frames"] / fps * a.slow)
                r = touch("axe", "swipe", "--start-x", str(x0), "--start-y", str(y0), "--end-x", str(x1), "--end-y", str(y1), "--duration", f"{dur:.2f}", "--delta", "4", "--udid", a.device, tries=8, pause=0.8)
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
        try:
            with open(os.path.join(app_dir, "frames.log"), "w") as frames_log:
                subprocess.run(["xcrun", "simctl", "spawn", a.device, "log", "show", "--style", "compact", "--info", "--debug",
                                "--start", frames_from, "--predicate", 'eventMessage CONTAINS "[frames]"'],
                               stdout=frames_log, stderr=subprocess.DEVNULL, text=True, timeout=180)
        except (subprocess.TimeoutExpired, OSError) as e:
            print(f"::warning::{slug}: no frame log ({e})", flush=True)
        # A slow recording (4x) runs to a minute and more: 60 s was not always enough to cut its frames.
        r = run("ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", video, "-vf", f"fps={a.fps}," + crop_filter(box, (sw, sh), 0.75), os.path.join(app_dir, "f%04d.png"), timeout=300)
        if r.returncode:
            print(f"::warning::{slug}: no frames from the recording: {r.stdout[-300:]}", flush=True)
        info["frames"] = len([n for n in os.listdir(app_dir) if n.startswith("f") and n.endswith(".png")])
    if a.trace_hz:
        info["trace_lines"] = take_trace(os.path.join(app_dir, "trace.jsonl"))
        info["trace_hz"] = a.trace_hz
    json.dump(info, open(os.path.join(app_dir, "app.json"), "w"), indent=2)
    print(f"{slug}: stage {w}x{h} at ({left:.1f}, {top:.1f}) pt, {info.get('frames', 0)} frames, touches {info['touches']}", flush=True)


started = time.time()
for slug in slugs:
    # Leave the step's 60 minutes room to finish cleanly: a demo cut off by the time limit leaves
    # half-written clips that break the comparison and the release.
    if time.time() - started > a.budget * 60:
        print(f"::warning::{slug} and later demos skipped: {a.budget} minutes of recording used", flush=True)
        break
    # One demo whose screenshot or link hangs (the simulator can stall for minutes on a slow
    # runner) must not cost every demo after it: boot the simulator again and try that demo once
    # more (runs 115 and 116 each lost a demo or two this way), then go on.
    for attempt in (1, 2):
        try:
            capture_one(slug)
            break
        except SystemExit as e:
            last = attempt == 2 or time.time() - started > a.budget * 60
            print(f"::warning::{slug}: app capture failed ({e}); "
                  + ("going on with the next demo" if last else "booting the simulator again and trying it once more"), flush=True)
            run("xcrun", "simctl", "shutdown", a.device, timeout=120)
            run("xcrun", "simctl", "boot", a.device, timeout=180)
            run("xcrun", "simctl", "bootstatus", a.device, "-b", timeout=300)
            time.sleep(20)
            if last:
                break


def frame_times(slug, fast):
    """The app logs `[frames] n= build=avg/p90 raster=avg/p90` (ms) each second it draws; read them
    while the demo's glass is kept moving (`&perf=1`), dropping the first two seconds."""
    url = f"babylink://app/scene/glass_lab?demo={slug}&w=334&h=340&slow=1&perf=1&fast={fast}"
    log = subprocess.Popen(
        ["xcrun", "simctl", "spawn", a.device, "log", "stream", "--style", "compact", "--level", "debug",
         "--predicate", 'eventMessage CONTAINS "[frames]"'],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    time.sleep(2)
    open_url(url)
    t0 = time.time()
    rows = []
    time.sleep(a.perf_seconds)
    log.terminate()
    out, _ = log.communicate(timeout=10)
    for line in out.splitlines():
        m = re.search(r"\[frames\] n=(\d+) build=([\d.]+)/([\d.]+) raster=([\d.]+)/([\d.]+)", line)
        if m:
            rows.append([int(m.group(1))] + [float(m.group(i)) for i in range(2, 6)])
    rows = rows[2:] if len(rows) > 3 else rows
    n = sum(r[0] for r in rows)
    if not n:
        return {"fast": fast, "seconds": round(time.time() - t0, 1), "frames": 0}
    w = lambda i: round(sum(r[0] * r[i] for r in rows) / n, 2)
    return {"fast": fast, "seconds": len(rows), "frames": n, "fps": round(n / max(len(rows), 1), 1),
            "build_avg": w(1), "build_p90": w(2), "raster_avg": w(3), "raster_p90": w(4)}


if a.perf:
    rounds = [frame_times(a.perf, fast) for fast in (0, 1, 0, 1)]
    lines = [f"Frame times of the {a.perf} demo with its glass kept moving (simulator, debug build; ms, avg/p90 per second):"]
    for r in rounds:
        label = "faster path " if r["fast"] else "reference   "
        if not r["frames"]:
            lines.append(f"{label} no [frames] lines read")
        else:
            lines.append(f"{label} {r['fps']:5.1f} fps  raster {r['raster_avg']:.2f}/{r['raster_p90']:.2f}  build {r['build_avg']:.2f}/{r['build_p90']:.2f}  ({r['frames']} frames)")
    text = "\n".join(lines) + "\n"
    print(text, flush=True)
    open(os.path.join(a.gate, "perf.txt"), "w").write(text)
    json.dump(rounds, open(os.path.join(a.gate, "perf.json"), "w"), indent=2)
