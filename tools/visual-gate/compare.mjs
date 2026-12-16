// Holds BabyLink's glass lab against the docs demos, demo by demo, and says where each stands.
//
//   node compare.mjs --lg <liquid-glass checkout> --gate <folder> [--out <folder>]
//
// <gate>/<slug>/ holds the docs recording (meta.json, ref/rest.png at 1.5x, ref/fNNNN.png at 0.75x:
// docs_capture.mjs) and the app's (app/rest.png and app/fNNNN.png, the same box with a margin
// round it, from the simulator: app_capture.py). The stage is found in the app's box first, by
// the offset that matches best, and that offset is used for every frame.
//
// At rest: the two stages, side by side and as a difference picture, scored by structural
// similarity (SSIM, on lightness, 8 px windows: 1 is the same picture) and by the mean colour
// difference (0-255 a channel).
// In motion: both recordings with their still frames dropped, matched to each other in order
// (dynamic time warping on SSIM), so a motion that has the docs' shape scores high whatever the
// simulator's frame rate; scored by the mean SSIM along the match. A motion that never starts in
// the app (its touch fell beside the control) scores 0.
//
// What counts as a match is in LIMITS below. The run fails when a demo is "off".
import { existsSync, mkdirSync, readdirSync, readFileSync, writeFileSync } from 'node:fs'
import path from 'node:path'
import { pathToFileURL } from 'node:url'

const args = process.argv.slice(2)
const opt = (name, fallback) => (args.includes(`--${name}`) ? args[args.indexOf(`--${name}`) + 1] : fallback)
const lg = path.resolve(opt('lg', 'liquid-glass'))
const gate = path.resolve(opt('gate', 'gate'))
const out = path.resolve(opt('out', path.join(gate, 'report')))
// Only these demos (comma separated), when given: the gate folder can hold more from today's cache.
const only = new Set(String(opt('demos', '')).split(/[ ,]+/).filter(Boolean))
const { decodePng, encodePng } = await import(pathToFileURL(path.join(lg, 'perf/lib/png.mjs')).href)

export const LIMITS = {
  // At rest: a match from here up; "close" down to the second figure; below it "off".
  restSsim: [0.9, 0.75],
  restDelta: [10, 24],
  // In motion, the mean SSIM along the matched frames.
  motionSsim: [0.85, 0.7],
  // The docs frame furthest from rest (the menu open, the dialog up) against the app frame most
  // like it: a mean over the whole motion can pass while the open state is laid out wrong.
  peakSsim: [0.85, 0.7],
  // The docs frame furthest from both ends of a motion (the middle of a morph) against the app
  // frame most like it: how the surface looks on its way, not only where it starts and lands.
  midSsim: [0.85, 0.7],
}

const read = (p) => decodePng(readFileSync(p))
const framesIn = (dir) => (existsSync(dir) ? readdirSync(dir).filter((n) => /^f\d+\.png$/.test(n)).sort().map((n) => path.join(dir, n)) : [])

/** Lightness (0-255) of `img`, resampled to w x h (box filter). */
function luma(img, w, h) {
  const out = new Float32Array(w * h)
  const sx = img.width / w, sy = img.height / h
  for (let y = 0; y < h; y++) {
    const y0 = Math.floor(y * sy), y1 = Math.max(y0 + 1, Math.floor((y + 1) * sy))
    for (let x = 0; x < w; x++) {
      const x0 = Math.floor(x * sx), x1 = Math.max(x0 + 1, Math.floor((x + 1) * sx))
      let s = 0, n = 0
      for (let yy = y0; yy < y1; yy++) for (let xx = x0; xx < x1; xx++) {
        const i = (yy * img.width + xx) * 4
        s += 0.299 * img.data[i] + 0.587 * img.data[i + 1] + 0.114 * img.data[i + 2]
        n++
      }
      out[y * w + x] = s / n
    }
  }
  return out
}

/** RGBA of `img` resampled to w x h (nearest), as a Buffer. */
function resample(img, w, h) {
  const d = Buffer.alloc(w * h * 4)
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    const sxp = Math.min(img.width - 1, Math.floor((x + 0.5) * img.width / w)), syp = Math.min(img.height - 1, Math.floor((y + 0.5) * img.height / h))
    img.data.copy(d, (y * w + x) * 4, (syp * img.width + sxp) * 4, (syp * img.width + sxp) * 4 + 4)
  }
  return { width: w, height: h, data: d }
}

/** Mean SSIM of two lightness planes of the same size, in 8 x 8 windows. */
function ssim(a, b, w, h, win = 8) {
  const C1 = (0.01 * 255) ** 2, C2 = (0.03 * 255) ** 2
  let total = 0, count = 0
  for (let y = 0; y + win <= h; y += win / 2) for (let x = 0; x + win <= w; x += win / 2) {
    let ma = 0, mb = 0
    for (let j = 0; j < win; j++) for (let i = 0; i < win; i++) { const k = (y + j) * w + x + i; ma += a[k]; mb += b[k] }
    const n = win * win
    ma /= n; mb /= n
    let va = 0, vb = 0, cov = 0
    for (let j = 0; j < win; j++) for (let i = 0; i < win; i++) {
      const k = (y + j) * w + x + i, da = a[k] - ma, db = b[k] - mb
      va += da * da; vb += db * db; cov += da * db
    }
    va /= n - 1; vb /= n - 1; cov /= n - 1
    total += ((2 * ma * mb + C1) * (2 * cov + C2)) / ((ma * ma + mb * mb + C1) * (va + vb + C2))
    count++
  }
  return count ? total / count : 0
}

const meanDelta = (A, B) => {
  let s = 0
  for (let i = 0; i < A.data.length; i += 4) s += Math.abs(A.data[i] - B.data[i]) + Math.abs(A.data[i + 1] - B.data[i + 1]) + Math.abs(A.data[i + 2] - B.data[i + 2])
  return s / (A.data.length / 4) / 3
}

/** Frames with the still ones dropped: a frame is kept when its lightness differs from the last
 * kept one by more than video noise. Items are {f, img}; kept ones get their index i and lightness l. */
function moving(items, w, h) {
  const kept = []
  let last = null
  items.forEach(({ f, img }, i) => {
    const l = luma(img, w, h)
    if (last) {
      // Over the whole frame and over its busiest tile (an 8 x 8 grid), so a small control that
      // moves (a checkbox's tick, a slider's knob, a toast in its band) counts as motion too.
      let d = 0
      const tiles = new Float64Array(64), counts = new Float64Array(64)
      for (let k = 0; k < l.length; k++) {
        const v = Math.abs(l[k] - last[k])
        d += v
        const t = Math.min(7, Math.floor(((k % w) * 8) / w)) + 8 * Math.min(7, Math.floor((Math.floor(k / w) * 8) / h))
        tiles[t] += v
        counts[t]++
      }
      let busiest = 0
      for (let t = 0; t < 64; t++) if (counts[t]) busiest = Math.max(busiest, tiles[t] / counts[t])
      if (d / l.length < 0.8 && busiest < 3) return
    }
    kept.push({ f, img, l, i })
    last = l
  })
  return kept
}

/** Dynamic time warping of two frame lists on 1 - SSIM: the matched pairs and their mean SSIM. */
function warp(A, B, w, h) {
  const n = A.length, m = B.length
  const cost = new Float64Array(n * m)
  for (let i = 0; i < n; i++) for (let j = 0; j < m; j++) cost[i * m + j] = 1 - ssim(A[i].l, B[j].l, w, h)
  const D = new Float64Array(n * m).fill(Infinity)
  for (let i = 0; i < n; i++) for (let j = 0; j < m; j++) {
    const c = cost[i * m + j]
    if (!i && !j) D[0] = c
    else D[i * m + j] = c + Math.min(i ? D[(i - 1) * m + j] : Infinity, j ? D[i * m + j - 1] : Infinity, i && j ? D[(i - 1) * m + j - 1] : Infinity)
  }
  const path = []
  let i = n - 1, j = m - 1
  while (i > 0 || j > 0) {
    path.push([i, j])
    const up = i ? D[(i - 1) * m + j] : Infinity, left = j ? D[i * m + j - 1] : Infinity, diag = i && j ? D[(i - 1) * m + j - 1] : Infinity
    if (diag <= up && diag <= left) { i--; j-- } else if (up <= left) i--
    else j--
  }
  path.push([0, 0])
  path.reverse()
  const mean = path.reduce((s, [a, b]) => s + (1 - cost[a * m + b]), 0) / path.length
  return { path, mean }
}

const grade = (v, [good, ok], higherBetter = true) =>
  higherBetter ? (v >= good ? 'match' : v >= ok ? 'close' : 'off') : (v <= good ? 'match' : v <= ok ? 'close' : 'off')
const worst = (...g) => (g.includes('off') ? 'off' : g.includes('close') ? 'close' : 'match')

/** Pictures side by side on white, with a gap. */
function strip(images, gap = 8) {
  const h = Math.max(...images.map((i) => i.height)), w = images.reduce((s, i) => s + i.width, 0) + gap * (images.length + 1)
  const d = Buffer.alloc(w * (h + 2 * gap) * 4, 255)
  let x0 = gap
  for (const im of images) {
    for (let y = 0; y < im.height; y++) im.data.copy(d, ((y + gap) * w + x0) * 4, y * im.width * 4, (y + 1) * im.width * 4)
    x0 += im.width + gap
  }
  return { width: w, height: h + 2 * gap, data: d }
}
const stack = (rows, gap = 0) => {
  const w = Math.max(...rows.map((r) => r.width)), h = rows.reduce((s, r) => s + r.height, 0) + gap * (rows.length - 1)
  const d = Buffer.alloc(w * h * 4, 255)
  let y0 = 0
  for (const r of rows) {
    for (let y = 0; y < r.height; y++) r.data.copy(d, ((y0 + y) * w) * 4, y * r.width * 4, (y + 1) * r.width * 4)
    y0 += r.height + gap
  }
  return { width: w, height: h, data: d }
}
/** Where two pictures differ: grey where they agree, red as far as they differ. */
function diffPicture(A, B) {
  const d = Buffer.alloc(A.data.length)
  for (let i = 0; i < A.data.length; i += 4) {
    const dv = (Math.abs(A.data[i] - B.data[i]) + Math.abs(A.data[i + 1] - B.data[i + 1]) + Math.abs(A.data[i + 2] - B.data[i + 2])) / 3
    const g = 0.299 * A.data[i] + 0.587 * A.data[i + 1] + 0.114 * A.data[i + 2]
    const base = 200 + g * 0.2
    const k = Math.min(1, dv / 60)
    d[i] = Math.round(base * (1 - k) + 230 * k); d[i + 1] = Math.round(base * (1 - k) + 30 * k); d[i + 2] = Math.round(base * (1 - k) + 40 * k); d[i + 3] = 255
  }
  return { width: A.width, height: A.height, data: d }
}

/** The `w` x `h` part of `img` from (x, y). */
function crop(img, x, y, w, h) {
  const d = Buffer.alloc(w * h * 4)
  for (let r = 0; r < h; r++) img.data.copy(d, r * w * 4, ((y + r) * img.width + x) * 4, ((y + r) * img.width + x + w) * 4)
  return { width: w, height: h, data: d }
}

/** Where the stage `R` sits in `A` (the stage with a margin round it): the offset with the best SSIM. */
function locate(R, A) {
  const k = 3 // search at a third of the size, then refine
  const rw = Math.floor(R.width / k), rh = Math.floor(R.height / k)
  const rl = luma(R, rw, rh)
  const small = { w: Math.floor(A.width / k), h: Math.floor(A.height / k) }
  const al = luma(A, small.w, small.h)
  let best = { s: -2, x: 0, y: 0 }
  for (let y = 0; y + rh <= small.h; y++) for (let x = 0; x + rw <= small.w; x++) {
    const part = new Float32Array(rw * rh)
    for (let j = 0; j < rh; j++) part.set(al.subarray((y + j) * small.w + x, (y + j) * small.w + x + rw), j * rw)
    const s = ssim(rl, part, rw, rh)
    if (s > best.s) best = { s, x, y }
  }
  let fine = { s: -2, x: best.x * k, y: best.y * k }
  const W = R.width, H = R.height, rlf = luma(R, W, H)
  for (let y = Math.max(0, best.y * k - k); y <= Math.min(A.height - H, best.y * k + k); y++)
    for (let x = Math.max(0, best.x * k - k); x <= Math.min(A.width - W, best.x * k + k); x++) {
      const c = crop(A, x, y, W, H)
      const s = ssim(rlf, luma(c, W, H), W, H)
      if (s > fine.s) fine = { s, x, y }
    }
  return fine
}

mkdirSync(out, { recursive: true })
const results = []
for (const slug of readdirSync(gate).filter((n) => existsSync(path.join(gate, n, 'meta.json')) && (!only.size || only.has(n))).sort()) {
  const dir = path.join(gate, slug)
  const meta = JSON.parse(readFileSync(path.join(dir, 'meta.json'), 'utf8'))
  const appInfo = existsSync(path.join(dir, 'app', 'app.json')) ? JSON.parse(readFileSync(path.join(dir, 'app', 'app.json'), 'utf8')) : null
  const refRest = path.join(dir, 'ref', 'rest.png')
  const appRest = path.join(dir, 'app', 'rest.png')
  const row = { slug, docs: meta.url, stage: meta.stage ? `${meta.stage.w}x${meta.stage.h}` : '-' }
  if (!existsSync(refRest) || !existsSync(appRest)) {
    row.status = 'missing'
    row.note = !existsSync(refRest) ? `no docs recording${meta.error ? `: ${meta.error}` : ''}` : 'no app screenshot'
    results.push(row)
    continue
  }
  const R = read(refRest)
  const Afull = read(appRest)
  const at = locate(R, Afull)
  row.offset = [at.x - Math.round((Afull.width - R.width) / 2), at.y - Math.round((Afull.height - R.height) / 2)]
  const A = crop(Afull, at.x, at.y, R.width, R.height)
  const W = R.width, H = R.height
  row.restSsim = +at.s.toFixed(3)
  row.restDelta = +meanDelta(R, A).toFixed(1)
  const restGrade = worst(grade(row.restSsim, LIMITS.restSsim), grade(row.restDelta, LIMITS.restDelta, false))
  const sheet = strip([R, A, diffPicture(R, A)])
  writeFileSync(path.join(out, `${slug}_rest.png`), encodePng(sheet.width, sheet.height, sheet.data))

  let motionGrade = 'match'
  // A demo whose app side has no motion frames was not recorded this run (only its rest shot was
  // carried over from an older run): its motion goes ungraded, not graded off.
  const appFramesHere = meta.touches.length ? framesIn(path.join(dir, 'app')) : []
  if (meta.touches.length && !appFramesHere.length) row.note = 'no app motion recording in this run; motion not graded'
  if (meta.touches.length && appFramesHere.length) {
    const refFiles = framesIn(path.join(dir, 'ref'))
    const appFiles = appFramesHere
    const mk = (meta.motion_scale ?? 0.75) / (meta.scale ?? 1.5)
    const mw = Math.round(W * mk), mh = Math.round(H * mk)
    const mx = Math.round(at.x * mk), my = Math.round(at.y * mk)
    const cut = (f) => {
      const img = read(f)
      return crop(img, Math.min(mx, img.width - mw), Math.min(my, img.height - mh), mw, mh)
    }
    const w = Math.max(16, Math.round(mw / 2)), h = Math.max(16, Math.round(mh / 2))
    // At most 160 frames a side: the warp below compares every pair, and a slowed app recording
    // with small moves counted can keep a thousand.
    const thin = (m, n = 160) => (m.length <= n ? m : Array.from({ length: n }, (_, k) => m[Math.round((k * (m.length - 1)) / (n - 1))]))
    // A frame cut short (a recording stopped by the step's time limit) is left out, not fatal.
    const load = (files, get) => files.flatMap((f) => {
      try { return [{ f, img: get(f) }] } catch { return [] }
    })
    const span = (m) => (m.length > 1 ? m.at(-1).i - m[0].i : 0)
    const refAll = moving(load(refFiles, read), w, h)
    const appAll = moving(load(appFiles, cut), w, h)
    const num = (f) => Number(/f(\d+)\.png$/.exec(f)?.[1] ?? 0)
    // Where each side's motion starts (its first frame that moves): side_by_side.py lines the
    // two halves up by it, as the app's touch times say when the touch returned, not when it landed.
    if (refAll.length > 1 && appAll.length > 1) {
      writeFileSync(path.join(dir, 'motion.json'), JSON.stringify({ ref_first: num(refAll[1].f), app_first: num(appAll[1].f) }))
    }
    // A demo with more than one touch (a popover opened, then closed) is scored motion by motion:
    // each side splits where it stood still longest, so a close the app plays wrong cannot hide
    // behind an open that matches, and the close is never cut off by the open's span.
    const parts = (all, count) => {
      if (count < 2 || all.length < 4) return [all]
      const moves = all.slice(1)
      let gapAt = -1, gap = 0
      for (let k = 1; k < moves.length; k++) {
        const g = moves[k].i - moves[k - 1].i
        if (g > gap) { gap = g; gapAt = k }
      }
      if (gapAt < 2 || moves.length - gapAt < 2) return [all]
      // The close starts from the open state: the last frame before the gap.
      return [[all[0], ...moves.slice(0, gapAt)], moves.slice(gapAt - 1)]
    }
    const taps = meta.touches.length
    const refParts = parts(refAll, taps)
    let appParts = parts(appAll, taps)
    if (refParts.length !== appParts.length) {
      row.note = `the docs moved in ${refParts.length} part(s), the app in ${appParts.length}`
      appParts = refParts.length === 1 ? [appAll] : appParts
    }
    // The app's recording can run on well past the docs' (a touch that hangs before it returns keeps
    // the recorder going), and then shows what the docs never recorded, such as a toast leaving.
    // So each part of the app keeps only its docs part's span of motion, timed from where each
    // first moves, with a quarter more to spare for an app that is a little slower.
    // The first kept frame of a part is still (at rest, or the open state); the motion starts at the second.
    const trim = (ref, app) => {
      if (!appInfo || ref.length < 3 || app.length < 3) return app
      const refSpan = (ref.at(-1).i - ref[1].i) / (meta.fps ?? 60)
      const limit = (refSpan * 1.25 + 0.25) * appInfo.fps * appInfo.slow
      const start = app[1].i
      const kept = [app[0], ...app.slice(1).filter((x) => x.i - start <= limit)]
      if (kept.length < app.length) row.appCut = (row.appCut ?? 0) + app.length - kept.length
      return kept
    }
    const names = refParts.length > 1 ? ['open', 'close'] : ['']
    const far = (m, from) => {
      let best = 0, bi = 0
      m.forEach((x, k) => {
        let d = 0
        for (let q = 0; q < x.l.length; q++) d += Math.abs(x.l[q] - from.l[q])
        if (d > best) { best = d; bi = k }
      })
      return bi
    }
    const dist = (a, b) => {
      let d = 0
      for (let q = 0; q < a.l.length; q++) d += Math.abs(a.l[q] - b.l[q])
      return d
    }
    const scores = []
    let refSteps = 0, appSteps = 0, refSecs = 0, appSecs = 0
    for (let k = 0; k < refParts.length; k++) {
      const refMoving = thin(refParts[k])
      const appMoving = thin(trim(refParts[k], appParts[Math.min(k, appParts.length - 1)]))
      refSteps += refMoving.length
      appSteps += appMoving.length
      refSecs += span(refMoving) / (meta.fps ?? 60)
      if (appInfo) appSecs += span(appMoving) / appInfo.fps / appInfo.slow
      if (appMoving.length < 3 || refMoving.length < 3) {
        scores.push({ name: names[k], motion: 0, peak: 0, mid: 0, off: appMoving.length < 3 ? 'app' : 'docs' })
        continue
      }
      const { path: p, mean } = warp(refMoving, appMoving, w, h)
      // The docs frame furthest from where this motion starts (the menu open, the dialog up).
      const peak = refMoving[far(refMoving, refMoving[0])]
      const peakSsim = Math.max(...appMoving.map((x) => ssim(peak.l, x.l, w, h)))
      // And the frame furthest from both its ends: the middle of the morph, where a surface that
      // shows its content too early or too sharp differs most, though both ends match.
      let mi = 0, mbest = -1
      refMoving.forEach((x, q) => {
        const d = Math.min(dist(x, refMoving[0]), dist(x, refMoving.at(-1)))
        if (d > mbest) { mbest = d; mi = q }
      })
      const midSsim = Math.max(...appMoving.map((x) => ssim(refMoving[mi].l, x.l, w, h)))
      scores.push({ name: names[k], motion: mean, peak: peakSsim, mid: midSsim })
      // Eight moments of the docs motion over the app frames matched to them.
      const picks = [...new Set(Array.from({ length: 8 }, (_, q) => Math.round((q * (refMoving.length - 1)) / 7)))]
      const pairs = picks.map((ri) => [refMoving[ri].img, appMoving[(p.find(([a]) => a === ri) ?? [0, 0])[1]].img])
      const motion = stack([strip(pairs.map(([r]) => r)), strip(pairs.map(([, a]) => a))])
      writeFileSync(path.join(out, `${slug}_motion${k ? '_' + names[k] : ''}.png`), encodePng(motion.width, motion.height, motion.data))
    }
    row.refSteps = refSteps
    row.appSteps = appSteps
    row.refSeconds = +refSecs.toFixed(2)
    if (appInfo) row.appSeconds = +appSecs.toFixed(2)
    if (row.appCut) row.note = [row.note, `${row.appCut} app frames past the docs' span left out`].filter(Boolean).join('; ')
    const lowest = (key) => Math.min(...scores.map((x) => x[key]))
    row.motionSsim = +lowest('motion').toFixed(3)
    row.peakSsim = +lowest('peak').toFixed(3)
    row.midSsim = +lowest('mid').toFixed(3)
    if (scores.some((x) => x.off)) {
      const x = scores.find((y) => y.off)
      row.note = [row.note, x.off === 'app' ? `nothing moved in the app${x.name ? ' (' + x.name + ')' : ''} (the touch missed, or the demo is laid out differently)` : 'the docs demo did not move'].filter(Boolean).join('; ')
      motionGrade = 'off'
    } else {
      motionGrade = worst(grade(row.motionSsim, LIMITS.motionSsim), grade(row.peakSsim, LIMITS.peakSsim), grade(row.midSsim, LIMITS.midSsim))
      if (scores.length > 1) row.note = [row.note, scores.map((x) => `${x.name} ${x.motion.toFixed(3)}/${x.peak.toFixed(3)}/${x.mid.toFixed(3)}`).join(', ')].filter(Boolean).join('; ')
    }
  }
  row.status = worst(restGrade, motionGrade)
  results.push(row)
}

const md = [
  '# Visual gate: BabyLink glass lab against liquidglass.onemorethink.dev/docs',
  '',
  `Limits: at rest SSIM >= ${LIMITS.restSsim[0]} and colour difference <= ${LIMITS.restDelta[0]} is a match (>= ${LIMITS.restSsim[1]} / <= ${LIMITS.restDelta[1]} close); in motion mean SSIM along the matched frames >= ${LIMITS.motionSsim[0]} (>= ${LIMITS.motionSsim[1]} close); the docs frame furthest from rest against the app frame most like it, SSIM >= ${LIMITS.peakSsim[0]} (>= ${LIMITS.peakSsim[1]} close); the docs frame furthest from both ends of a motion (the middle of a morph) against the app frame most like it, SSIM >= ${LIMITS.midSsim[0]} (>= ${LIMITS.midSsim[1]} close). A demo touched more than once is scored motion by motion (open, close), each by its lowest figure.`,
  '',
  '| Demo | Status | Rest SSIM | Colour diff | Motion SSIM | Peak SSIM | Mid SSIM | Frames docs/app | Note |',
  '| --- | --- | --- | --- | --- | --- | --- | --- | --- |',
  ...results.map((r) => `| ${r.slug} | ${r.status} | ${r.restSsim ?? ''} | ${r.restDelta ?? ''} | ${r.motionSsim ?? ''} | ${r.peakSsim ?? ''} | ${r.midSsim ?? ''} | ${r.refSteps ?? ''}${r.appSteps !== undefined ? '/' + r.appSteps : ''} | ${r.note ?? ''} |`),
  '',
  'Pictures: <slug>_rest.png is docs | app | where they differ (red); <slug>_motion.png is the docs motion (top) over the app frames matched to it (bottom).',
]
writeFileSync(path.join(out, 'report.md'), md.join('\n') + '\n')
writeFileSync(path.join(out, 'report.json'), JSON.stringify({ limits: LIMITS, results }, null, 2))
console.log(md.join('\n'))
const off = results.filter((r) => r.status === 'off' || r.status === 'missing')
if (off.length) {
  console.log(`\n::error::visual gate: ${off.length} of ${results.length} demos are off the docs: ${off.map((r) => r.slug).join(', ')}`)
  process.exitCode = 1
}
