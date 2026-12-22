#!/usr/bin/env python3
"""Records UiUi's own KitGallery (https://github.com/ktiays/UiUi, MIT, Copyright (c) 2025-2026
ktiays), built for the browser on its WebGL 2 backend, as the reference for Pocket's UiUi glass
(@pocket/uiui_glass). For each component page: a still at rest, then a recording of taps and
drags on it, in a phone-sized viewport (402 x 874 points, 3 device px per point).

    capture.py <base url> <out dir> [component ...]
"""
import json
import sys
import time
import urllib.parse
from pathlib import Path

from playwright.sync_api import sync_playwright

W, H, DPR = 402, 874, 3

# Gestures per page, in page points: ("tap", x, y), ("drag", x0, y0, x1, y1, seconds), ("wait", s).
# Points are where KitGallery's phone layout puts the controls; the stills show where they are.
GESTURES = {
    # Fractions of the 402 x 874 pt page, read from the stills of run 1.
    "Tab Bar": [("wait", 1.0), ("tap", 0.498, 0.951), ("wait", 1.5), ("tap", 0.711, 0.951), ("wait", 1.5),
                ("tap", 0.286, 0.951), ("wait", 1.5), ("hold", 0.286, 0.951, 1.0), ("wait", 1.0),
                ("drag", 0.286, 0.951, 0.711, 0.951, 1.2), ("wait", 1.5)],
    "Liquid Lens": [("wait", 1.0), ("tap", 0.2, 0.31), ("wait", 1.5), ("hold", 0.4, 0.31, 1.0), ("wait", 1.0),
                    ("drag", 0.17, 0.31, 0.25, 0.31, 0.8), ("wait", 1.5)],
    "Switch": [("wait", 1.0), ("tap", 0.84, 0.173), ("wait", 1.5), ("tap", 0.84, 0.173), ("wait", 1.5),
               ("hold", 0.84, 0.232, 1.0), ("wait", 1.0), ("drag", 0.81, 0.173, 0.87, 0.173, 0.8), ("wait", 1.5)],
    "Segmented Control": [("wait", 1.0), ("tap", 0.78, 0.175), ("wait", 1.5), ("tap", 0.22, 0.175), ("wait", 1.5),
                          ("drag", 0.22, 0.175, 0.78, 0.175, 1.0), ("wait", 1.5)],
    "Slider": [("wait", 1.0), ("hold", 0.5, 0.453, 1.0), ("wait", 1.0), ("drag", 0.5, 0.453, 0.85, 0.453, 1.0), ("wait", 1.5)],
}


def main() -> None:
    base, out = sys.argv[1], Path(sys.argv[2])
    names = sys.argv[3:] or list(GESTURES)
    out.mkdir(parents=True, exist_ok=True)
    report = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist", "--enable-webgl"])
        for name in names:
            slug = name.lower().replace(" ", "_").replace("&", "and")
            ctx = browser.new_context(
                viewport={"width": W, "height": H}, device_scale_factor=DPR,
                record_video_dir=str(out / f"video_{slug}"), record_video_size={"width": W * 2, "height": H * 2},
                has_touch=False,
            )
            page = ctx.new_page()
            logs = []
            page.on("console", lambda m: logs.append(m.text))
            q = urllib.parse.urlencode({"component": name, "appearance": "dark", "backend": "webgl"})
            page.goto(f"{base}/index.html?{q}")
            time.sleep(6)
            page.screenshot(path=str(out / f"{slug}_rest.png"))
            for g in GESTURES.get(name, [("wait", 2)]):
                if g[0] == "wait":
                    time.sleep(g[1])
                elif g[0] == "tap":
                    x, y = g[1] * W, g[2] * H
                    page.mouse.move(x, y)
                    page.mouse.down()
                    time.sleep(0.12)
                    page.mouse.up()
                elif g[0] == "hold":
                    x, y = g[1] * W, g[2] * H
                    page.mouse.move(x, y)
                    page.mouse.down()
                    time.sleep(g[3])
                    page.mouse.up()
                elif g[0] == "drag":
                    x0, y0, x1, y1, secs = g[1] * W, g[2] * H, g[3] * W, g[4] * H, g[5]
                    page.mouse.move(x0, y0)
                    page.mouse.down()
                    steps = max(2, int(secs * 60))
                    for i in range(1, steps + 1):
                        t = i / steps
                        page.mouse.move(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t)
                        time.sleep(secs / steps)
                    page.mouse.up()
            page.screenshot(path=str(out / f"{slug}_end.png"))
            video = page.video.path() if page.video else None
            ctx.close()
            if video:
                Path(video).rename(out / f"{slug}.webm")
            (out / f"{slug}_console.txt").write_text("\n".join(logs))
            report.append({"component": name, "slug": slug})
        browser.close()
    (out / "report.json").write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
