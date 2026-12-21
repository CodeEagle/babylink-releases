#!/usr/bin/env python3
"""The docs' glass and the app's glass, value by value and frame by frame.

    python3 trace_compare.py --gate <folder> --shaders <pocket_flutter/shaders> --out <folder> [--demos a,b]

Reads, for each demo of the gate folder:
  ref/trace.jsonl  every WebGL draw of the docs page, frame by frame (docs_capture.mjs): the
                   uniforms by name, the canvas's box (CSS px) and its opacity on the page
  app/trace.jsonl  every build of a glass surface in the glass lab (pocket_view's
                   glass_engine.dart, `?trace=1&hz=N`): the shader's floats, its canvas (guest px)
                   and opacity; the floats are named here from glass_engine.frag / glass_lens.frag

Both sides step their motion the same time a frame (meta.json's fps, app.json's trace_hz). The
two are lined up where the motion starts after the first touch, each view of the docs is paired
with the app's surface that moves the most like it, and every value both draw with is compared
on the docs' frames. Writes <out>/trace.md (the table), <out>/trace_<slug>.json (the curves) and,
with matplotlib, <out>/trace_<slug>.png (the curves that differ most, docs and app).
"""
import argparse, json, math, os, re, sys

ap = argparse.ArgumentParser()
ap.add_argument("--gate", required=True)
ap.add_argument("--shaders", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--demos", default="")
a = ap.parse_args()
os.makedirs(a.out, exist_ok=True)

SWZ = {c: i for i, c in enumerate("xyzw")} | {c: i for i, c in enumerate("rgba")}


def layout(frag):
    """name -> list of float indexes after uSize, from the shader's `#define`s (rows in mat4s)."""
    rows, out = {}, {}
    defs = re.findall(r"^#define\s+(u\w+)\s+(.+?)\s*(?://.*)?$", open(frag).read(), re.M)
    for name, body in defs:
        m = re.match(r"uM(\d+)\[(\d)\]$", body)
        if m:
            rows[name] = int(m.group(1)) * 4 + int(m.group(2))
    for name, body in defs:
        if name in rows:
            out[name] = [rows[name] * 4 + i for i in range(4)]
            continue
        m = re.search(r"\b(u\w+)\.([xyzwrgba]{1,4})\b", body)
        if m and m.group(1) in rows:
            out[name] = [rows[m.group(1)] * 4 + SWZ[c] for c in m.group(2)]
    return out


LAYOUT = {"engine": layout(os.path.join(a.shaders, "glass_engine.frag")),
          "lens": layout(os.path.join(a.shaders, "glass_lens.frag"))}
# The lens names its unit `uUnitCss` (logical px per design unit); the engine `uUnit`.
UNIT = {"engine": "uUnit", "lens": "uUnitCss"}


def first(v, i=0, d=0.0):
    return v[i] if isinstance(v, list) and len(v) > i else d


def metrics_ref(d):
    u = d["u"]
    box = d["box"]
    if "uCssPx" in u:  # the engine: CSS px per design unit = 1 / uCssPx
        unit = 1 / max(first(u["uCssPx"]), 1e-6)
    else:  # the controls' lens: uUnit in canvas device px
        dev = d["px"][0] / max(box[2], 1e-6)
        unit = first(u.get("uUnit"), 0, 1) / max(dev, 1e-6)
    c, h = u.get("uCenter", [0, 0]), u.get("uHalf", [0, 0])
    m = {"x": box[0] + first(c, 0) * unit, "y": box[1] + first(c, 1) * unit,
         "w": 2 * first(h, 0) * unit, "h": 2 * first(h, 1) * unit,
         "radius": first(u.get("uRadius"), 0) * unit, "opacity": d.get("opacity", 1)}
    for k, v in u.items():
        if k in ("uSize", "uCssPx", "uUnit", "uDevicePx", "uCenter", "uHalf", "uRoom"):
            continue
        for i, x in enumerate(v if isinstance(v, list) else [v]):
            m[f"{k}.{i}" if len(v) > 1 else k] = x
    return m


def metrics_app(line):
    eff = line.get("effect", "engine")
    lay, f = LAYOUT[eff], line["u"]
    val = lambda n: [f[i] if i < len(f) else 0.0 for i in lay.get(n, [])]
    unit = max(first(val(UNIT[eff]), 0, 1), 1e-6)
    cv = line["canvas"]
    c, h = val("uCenter"), val("uHalf")
    m = {"x": cv[0] + first(c, 0) * unit, "y": cv[1] + first(c, 1) * unit,
         "w": 2 * first(h, 0) * unit, "h": 2 * first(h, 1) * unit,
         "radius": first(val("uRadius"), 0) * unit, "opacity": line.get("opacity", 1)}
    for n in lay:
        if n in ("uCanvas", "uCanvas2", "uCenter", "uHalf", UNIT[eff], "uDevicePx", "uRoom", "uFast") or re.match(r"uU\d+$|uR\d+$", n):
            continue
        v = val(n)
        for i, x in enumerate(v):
            m[f"{n}.{i}" if len(v) > 1 else n] = x
    return m


def read_jsonl(p):
    out = []
    for ln in open(p):
        ln = ln.strip()
        if ln:
            try:
                out.append(json.loads(ln))
            except json.JSONDecodeError:
                pass
    return out


def ref_series(path):
    """view -> {frame: metrics}, the last draw of each view in a frame that has a body."""
    views = {}
    for row in read_jsonl(path):
        for d in row["draws"]:
            if "uCenter" not in d["u"] or "uHalf" not in d["u"]:
                continue
            views.setdefault(d["view"], {})[row["f"]] = metrics_ref(d)
    return views


def app_series(path):
    """surface id -> {frame: metrics}, the last build of each surface in a frame."""
    views, kinds = {}, {}
    for line in read_jsonl(path):
        if "f" not in line or "id" not in line:
            continue
        views.setdefault(line["id"], {})[line["f"]] = metrics_app(line)
        kinds[line["id"]] = line.get("kind", line.get("effect"))
    return views, kinds


def filled(series, f0, f1):
    """Frames f0..f1 with each frame holding the last value drawn at or before it (None before the first)."""
    keys = sorted(series)
    out, j, last = [], 0, None
    for f in range(f0, f1 + 1):
        while j < len(keys) and keys[j] <= f:
            last = series[keys[j]]
            j += 1
        out.append(last)
    return out


SHAPE = ("x", "y", "w", "h", "radius", "opacity")


def differs(m0, m1, eps=0.05):
    """Any value changed: the shape by more than eps px, any other value by more than 0.5%."""
    if m0 is None or m1 is None:
        return m0 is not m1
    for k in set(m0) | set(m1):
        a0, a1 = m0.get(k, 0), m1.get(k, 0)
        lim = eps if k in ("x", "y", "w", "h", "radius") else max(0.005, 0.005 * max(abs(a0), abs(a1)))
        if abs(a1 - a0) > lim:
            return True
    return False


def onset(series_by_view, after):
    """First frame >= after at which any view's shape changes from the frame before."""
    best = None
    for s in series_by_view.values():
        keys = sorted(k for k in s if k >= after)
        prev = None
        for f in sorted(s):
            if f < after:
                prev = s[f]
                continue
            if prev is not None and differs(prev, s[f]) or prev is None and f > after:
                best = f if best is None else min(best, f)
                break
            prev = s[f]
    return best


def app_onset(series_by_view, gap):
    """The app's trace holds its opening too: the motion is the first change after `gap` idle frames."""
    frames = sorted({f for s in series_by_view.values() for f in s})
    for i in range(1, len(frames)):
        if frames[i] - frames[i - 1] >= gap:
            return frames[i]
    return frames[0] if frames else None


def shape_distance(r, p):
    n, d = 0, 0.0
    for mr, mp in zip(r, p):
        if mr is None or mp is None:
            continue
        d += abs(mr["w"] - mp["w"]) + abs(mr["h"] - mp["h"])
        n += 1
    return d / n if n else math.inf


def long_frames(path, limit_us=17000):
    """The app's frames whose build or raster took longer than limit_us, from Flutter's frame timings."""
    rows = [r for r in read_jsonl(path) if r.get("timing")]
    if not rows:
        return None
    longs = [r for r in rows if r["build"] > limit_us or r["raster"] > limit_us]
    worst = sorted(longs, key=lambda r: -max(r["build"], r["raster"]))[:6]
    return {"frames": len(rows), "long": len(longs),
            "worst": [{"build_ms": round(r["build"] / 1000, 1), "raster_ms": round(r["raster"] / 1000, 1), "span_ms": round(r["span"] / 1000, 1)} for r in worst]}


def compare(slug):
    folder = os.path.join(a.gate, slug)
    rp, pp = os.path.join(folder, "ref", "trace.jsonl"), os.path.join(folder, "app", "trace.jsonl")
    if not (os.path.exists(rp) and os.path.exists(pp)):
        return {"slug": slug, "error": "no trace" + ("" if os.path.exists(rp) else " from the docs") + ("" if os.path.exists(pp) else " from the app")}
    meta = json.load(open(os.path.join(folder, "meta.json")))
    app = json.load(open(os.path.join(folder, "app", "app.json")))
    fps = meta.get("fps", 60)
    if app.get("trace_hz") and abs(app["trace_hz"] - fps) > 0.5:
        return {"slug": slug, "error": f"the docs stepped {fps} fps and the app {app['trace_hz']}"}
    ref = ref_series(rp)
    got, kinds = app_series(pp)
    if not ref or not got:
        return {"slug": slug, "error": f"empty trace (docs {len(ref)} views, app {len(got)} surfaces)"}
    touch = meta["touches"][0]["frame"] if meta.get("touches") else 0
    r0 = onset(ref, touch)
    p0 = app_onset(got, max(10, round(fps / 4)))
    if r0 is None or p0 is None:
        return {"slug": slug, "error": f"no motion found (docs {r0}, app {p0})"}
    last_ref = max(max(s) for s in ref.values())
    span = last_ref - r0
    lead = min(r0 - min(min(s) for s in ref.values()), round(fps / 6))
    pairs, used = [], set()
    for rv, rs in sorted(ref.items(), key=lambda kv: -len(kv[1])):
        rr = filled(rs, r0 - lead, r0 + span)
        best = None
        for pid, ps in got.items():
            if pid in used:
                continue
            pr = filled(ps, p0 - lead, p0 + span)
            dist = shape_distance(rr, pr)
            if best is None or dist < best[0]:
                best = (dist, pid, pr)
        if best is None or best[0] == math.inf:
            continue
        used.add(best[1])
        pairs.append((rv, best[1], rr, best[2]))
    result = {"slug": slug, "fps": fps, "docs_start": r0, "app_start": p0, "frames": span + lead + 1, "lead": lead, "views": []}
    for rv, pid, rr, pr in pairs:
        # Positions from where each side's body rests before the motion: the two lay their pages out apart.
        base_r = next((m for m in rr if m), None)
        base_p = next((m for m in pr if m), None)
        keys = sorted({k for m in rr if m for k in m} & {k for m in pr if m for k in m})
        rows = []
        curves = {}
        for k in keys:
            rel = k in ("x", "y")
            cr = [None if m is None else m.get(k, 0) - (base_r[k] if rel else 0) for m in rr]
            cp = [None if m is None else m.get(k, 0) - (base_p[k] if rel else 0) for m in pr]
            both = [(x, y) for x, y in zip(cr, cp) if x is not None and y is not None]
            if not both:
                continue
            rng = max(x for x, _ in both) - min(x for x, _ in both)
            prng = max(y for _, y in both) - min(y for _, y in both)
            if rng < 1e-3 and prng < 1e-3 and abs(both[0][0] - both[0][1]) < 1e-3:
                continue  # neither side moves it and both hold the same
            diffs = [abs(x - y) for x, y in both]
            worst = max(range(len(diffs)), key=diffs.__getitem__)
            scale = max(rng, abs(both[0][0]), 1e-6)
            rows.append({"value": k, "docs_range": round(rng, 4), "app_range": round(prng, 4),
                         "max_diff": round(diffs[worst], 4), "at_ms": round((worst - lead) * 1000 / fps),
                         "share": round(diffs[worst] / scale, 3), "mean_diff": round(sum(diffs) / len(diffs), 4)})
            curves[k] = {"docs": [None if x is None else round(x, 4) for x in cr], "app": [None if y is None else round(y, 4) for y in cp]}
        rows.sort(key=lambda r: -r["share"])
        result["views"].append({"docs_view": rv, "app_surface": pid, "app_kind": kinds.get(pid), "values": rows, "curves": curves})
    return result


def chart(res, path):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception:
        return False
    panels = []
    for v in res["views"]:
        for row in v["values"][:6]:
            panels.append((v, row))
    if not panels:
        return False
    cols = 2
    rows = (len(panels) + 1) // cols
    fig, axes = plt.subplots(rows, cols, figsize=(11, 2.6 * rows), squeeze=False)
    t = [(i - res["lead"]) * 1000 / res["fps"] for i in range(res["frames"])]
    for ax, (v, row) in zip(axes.flat, panels):
        c = v["curves"][row["value"]]
        ax.plot(t, [float("nan") if x is None else x for x in c["docs"]], label="docs", lw=1.6)
        ax.plot(t, [float("nan") if x is None else x for x in c["app"]], label="app", lw=1.2, ls="--")
        ax.set_title(f"{v['app_kind']} {row['value']}  (max diff {row['max_diff']} at {row['at_ms']} ms)", fontsize=9)
        ax.tick_params(labelsize=7)
        ax.grid(alpha=0.3)
    for ax in list(axes.flat)[len(panels):]:
        ax.axis("off")
    axes.flat[0].legend(fontsize=8)
    fig.suptitle(f"{res['slug']}: docs vs app, {res['fps']} frames a second (ms from the start of the motion)", fontsize=10)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)
    return True


slugs = [s for s in (a.demos.split(",") if a.demos else sorted(os.listdir(a.gate))) if os.path.isdir(os.path.join(a.gate, s))]
lines = ["# Glass values, docs vs app, frame by frame", ""]
for slug in slugs:
    res = compare(slug)
    if res.get("error"):
        lines.append(f"- **{slug}:** {res['error']}")
        continue
    json.dump(res, open(os.path.join(a.out, f"trace_{slug}.json"), "w"))
    drawn = chart(res, os.path.join(a.out, f"trace_{slug}.png"))
    lines.append(f"## {slug}: {res['frames']} frames at {res['fps']} fps (docs from frame {res['docs_start']}, app from {res['app_start']}){'' if drawn else ', no chart'}")
    lf = long_frames(os.path.join(a.gate, slug, "app", "trace.jsonl"))
    if lf:
        worst = ", ".join(f"build {w['build_ms']} ms / raster {w['raster_ms']} ms" for w in lf["worst"])
        lines.append(f"- app frames over 17 ms (a missed 60 Hz frame): {lf['long']} of {lf['frames']}{': ' + worst if worst else ''}")
    for v in res["views"]:
        lines.append(f"- docs view {v['docs_view']} ~ app {v['app_kind']} surface:")
        for row in v["values"][:10]:
            lines.append(f"  - {row['value']}: off by up to {row['max_diff']} at {row['at_ms']} ms ({row['share'] * 100:.0f}% of its range; docs range {row['docs_range']}, app {row['app_range']})")
    lines.append("")
open(os.path.join(a.out, "trace.md"), "w").write("\n".join(lines) + "\n")
print("\n".join(lines))
