// Records each gate demo on the liquidglass.onemorethink.dev docs: its hero stage at rest, then
// its motion frame by frame on a frozen clock (1/60 s a frame), cropped to the stage.
//
//   node docs_capture.mjs --lg <liquid-glass checkout> --url https://liquidglass.onemorethink.dev \
//        --out <folder> [--demos all|popover,tabs]
//
// Built on the recorder of bilalgursen/liquid-glass (perf/kit/frames.mjs, perf/lib/*.mjs, MIT,
// Copyright (c) 2026 Bilal Abdullah Gürşen): its browser driver, its frozen clock and its PNG
// coder are loaded from the checkout given with --lg. The phone is an iPhone 16 Pro's screen
// (402 x 874 CSS px at 3x), the size BabyLink's simulator runs use.
//
// Kept per demo in <out>/<slug>/:
//   ref/rest.png    the stage at rest, scaled to 1.5x
//   ref/fNNNN.png   the stage through the motion, every frame, scaled to 0.75x (frames 0-2 at rest)
//   meta.json       the colour scheme, the stage's size in CSS px, where each touch fell as fractions of the stage
//                   and on which frame, and the frame count
import { existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import path from 'node:path'
import { pathToFileURL } from 'node:url'
import { DEMOS, PER_60, STEP_MS, demosOf } from './demos.mjs'

const args = process.argv.slice(2)
const opt = (name, fallback) => (args.includes(`--${name}`) ? args[args.indexOf(`--${name}`) + 1] : fallback)
const lg = path.resolve(opt('lg', 'liquid-glass'))
const url = opt('url', 'https://liquidglass.onemorethink.dev').replace(/\/$/, '')
const out = path.resolve(opt('out', 'gate'))
const demos = demosOf(opt('demos', 'all'))
// The docs follow the phone's light or dark setting (prefers-color-scheme); --scheme picks it.
const scheme = opt('scheme', 'dark') === 'light' ? 'light' : 'dark'
const SCALE_DOWN = 2 // 3x screenshots: the rest picture kept at 1.5x
const MOTION_DOWN = 4 // and the motion frames at 0.75x

const lib = (p) => import(pathToFileURL(path.join(lg, p)).href)
const { launch, openTab, sleep, needWebSocket } = await lib('perf/lib/cdp.mjs')
const { clockSource } = await lib('perf/lib/clock.mjs')
const { decodePng, encodePng } = await lib('perf/lib/png.mjs')
needWebSocket()

const PHONE = {
  width: 402,
  height: 874,
  dpr: 3,
  cpu: 1,
  userAgent: 'Mozilla/5.0 (Linux; Android 13; M2101K6G) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36',
}
const EPOCH = Date.UTC(2026, 11, 3, 9, 41, 0)

// From perf/kit/frames.mjs: a real frame of the browser, and every image the page is loading,
// have come in before a frame is taken; the caret does not blink.
const PRELUDE = `(() => {
  if (window.__rec) return
  const nRaf = window.requestAnimationFrame.bind(window)
  try { sessionStorage.setItem('liquid-glass-entered', '1') } catch {}
  document.addEventListener('DOMContentLoaded', () => { const st = document.createElement('style'); st.textContent = '*{caret-color:transparent!important}'; document.head.append(st) })
  const idle = () => new Promise((r) => { const c = new MessageChannel(); c.port1.onmessage = () => r(); c.port2.postMessage(0) })
  const loading = new Set()
  const nNow = performance.now.bind(performance)
  const src = Object.getOwnPropertyDescriptor(HTMLImageElement.prototype, 'src')
  Object.defineProperty(HTMLImageElement.prototype, 'src', { ...src, set(v) {
    if (!loading.has(this)) {
      loading.add(this)
      const done = () => { loading.delete(this); this.removeEventListener('load', done); this.removeEventListener('error', done) }
      this.addEventListener('load', done); this.addEventListener('error', done)
    }
    src.set.call(this, v)
  } })
  const frame = async () => { await new Promise((r) => nRaf(r)); for (let i = 0; i < 6; i++) await idle(); await new Promise((r) => nRaf(r)); await idle(); await idle() }
  window.__rec = {
    async settle() {
      await frame()
      const t = nNow()
      while (loading.size && nNow() - t < 3000) await frame()
      loading.clear()
      await frame()
    },
  }
})()`
// Every WebGL draw's uniforms, by name, with its canvas's box and opacity as the page shows it:
// the values the glass is drawn with, frame by frame (ref/trace.jsonl), for trace_compare.py.
const GLTRACE = `(() => {
  if (window.__glTrace || !window.WebGL2RenderingContext) return
  const P = WebGL2RenderingContext.prototype
  const UBO = 0x8a11
  const names = new WeakMap(), progs = new WeakMap(), state = new WeakMap(), using = new WeakMap(), views = new WeakMap()
  const bound = new WeakMap(), bases = new WeakMap(), mirror = new WeakMap(), layouts = new WeakMap()
  let nextView = 0, draws = []
  const gul = P.getUniformLocation
  P.getUniformLocation = function (prog, name) { const l = gul.call(this, prog, name); if (l) { names.set(l, name); progs.set(l, prog) } return l }
  const up = P.useProgram
  P.useProgram = function (p) { using.set(this, p); return up.call(this, p) }
  for (const [fn, n] of [['uniform1f', 1], ['uniform2f', 2], ['uniform3f', 3], ['uniform4f', 4], ['uniform1i', 1]]) {
    const o = P[fn]
    P[fn] = function (l, a, b, c, d) {
      const nm = l && names.get(l), pr = l && progs.get(l)
      if (nm && pr) { let m = state.get(pr); if (!m) state.set(pr, (m = new Map())); m.set(nm, [a, b, c, d].slice(0, n)) }
      return o.call(this, l, a, b, c, d)
    }
  }
  // Uniform blocks (the controls' lens): a copy of every uniform buffer's bytes, read by name at a draw.
  const bb = P.bindBuffer
  P.bindBuffer = function (t, buf) { if (t === UBO) bound.set(this, buf); return bb.call(this, t, buf) }
  const bbase = P.bindBufferBase
  P.bindBufferBase = function (t, i, buf) { if (t === UBO) { bound.set(this, buf); let m = bases.get(this); if (!m) bases.set(this, (m = [])); m[i] = buf } return bbase.call(this, t, i, buf) }
  const bdata = P.bufferData
  P.bufferData = function (t, d, ...r) {
    if (t === UBO) { const buf = bound.get(this); if (buf) mirror.set(buf, typeof d === 'number' ? new Uint8Array(d) : new Uint8Array(d.buffer ? d.buffer.slice(d.byteOffset, d.byteOffset + d.byteLength) : d)) }
    return bdata.call(this, t, d, ...r)
  }
  const bsub = P.bufferSubData
  P.bufferSubData = function (t, off, d, so, len) {
    if (t === UBO) {
      const buf = bound.get(this), m = buf && mirror.get(buf)
      if (m && d) {
        const el = d.BYTES_PER_ELEMENT || 1
        const src = new Uint8Array(d.buffer, d.byteOffset + (so || 0) * el, len ? len * el : d.byteLength - (so || 0) * el)
        m.set(src.subarray(0, Math.max(0, Math.min(src.length, m.length - off))), off)
      }
    }
    return bsub.call(this, t, off, d, so, len)
  }
  const SIZE = { 0x1406: 1, 0x8b50: 2, 0x8b51: 3, 0x8b52: 4 }
  const blockValues = (gl, p) => {
    let lay = layouts.get(p)
    if (!lay) {
      lay = []
      const n = gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS)
      const idx = Array.from({ length: n }, (_, i) => i)
      const offs = n ? gl.getActiveUniforms(p, idx, gl.UNIFORM_OFFSET) : []
      const blocks = n ? gl.getActiveUniforms(p, idx, gl.UNIFORM_BLOCK_INDEX) : []
      for (const i of idx) {
        const info = gl.getActiveUniform(p, i)
        if (blocks[i] < 0 || !SIZE[info.type]) continue
        lay.push([info.name.replace(/^.*\./, ''), offs[i], SIZE[info.type], gl.getActiveUniformBlockParameter(p, blocks[i], gl.UNIFORM_BLOCK_BINDING)])
      }
      layouts.set(p, lay)
    }
    const out = {}
    for (const [name, off, size, binding] of lay) {
      const buf = (bases.get(gl) || [])[binding], m = buf && mirror.get(buf)
      if (!m) continue
      const f = new Float32Array(m.buffer, m.byteOffset + off, size)
      out[name] = Array.from(f)
    }
    return out
  }
  const r4 = (x) => Math.round(x * 1e4) / 1e4
  const rec = (gl) => {
    const p = using.get(gl)
    if (!p) return
    const u = {}
    const m = state.get(p)
    if (m) for (const [k, v] of m) u[k] = v.map(r4)
    try { for (const [k, v] of Object.entries(blockValues(gl, p))) u[k] = v.map(r4) } catch {}
    if (!u.uSize && !u.uCenter) return
    const c = gl.canvas
    if (!views.has(c)) views.set(c, nextView++)
    let op = 1
    for (let e = c; e && e.nodeType === 1; e = e.parentElement) op *= Number(getComputedStyle(e).opacity)
    const b = c.getBoundingClientRect()
    draws.push({ view: views.get(c), box: [b.x, b.y, b.width, b.height].map((x) => Math.round(x * 100) / 100), px: [c.width, c.height], opacity: r4(op), u })
  }
  for (const fn of ['drawArrays', 'drawElements']) { const o = P[fn]; P[fn] = function (...a) { try { rec(this) } catch {} return o.apply(this, a) } }
  window.__glTrace = { take() { const d = draws; draws = []; return JSON.stringify(d) } }
})()`
const CLOCK = `${clockSource({ epoch: EPOCH })};window.__clock.freeze()`
const HERO = `(document.querySelector('main .bg-stage') ?? document.querySelector('.bg-stage'))`

const stageBox = (tab) =>
  tab.evaluate(`(() => { const r = ${HERO}?.getBoundingClientRect(); return r ? { x: r.x, y: r.y, w: r.width, h: r.height } : null })()`)
const boxOf = (tab, t) =>
  tab.evaluate(`(() => {
    const root = ${HERO} ?? document
    let els = [...root.querySelectorAll(${JSON.stringify(t.sel)})]
    const text = ${JSON.stringify(t.text ?? null)}
    if (text) els = els.filter((e) => (e.getAttribute('aria-label') || e.textContent || '').trim().startsWith(text))
    els = els.filter((e) => e.getClientRects().length)
    const el = els[${t.nth ?? 0}]
    if (!el) return null
    const r = el.getBoundingClientRect()
    return { x: r.x, y: r.y, w: r.width, h: r.height }
  })()`)

/** Box-average `img` (RGBA) down by `k` and crop it to `box` (screen px), as a PNG buffer. */
function cropDown(img, box, k) {
  const x0 = Math.max(0, Math.round(box.x)), y0 = Math.max(0, Math.round(box.y))
  const w = Math.floor(Math.min(img.width - x0, Math.round(box.w)) / k)
  const h = Math.floor(Math.min(img.height - y0, Math.round(box.h)) / k)
  const data = Buffer.alloc(w * h * 4)
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      let r = 0, g = 0, b = 0, a = 0
      for (let dy = 0; dy < k; dy++) {
        let i = ((y0 + y * k + dy) * img.width + x0 + x * k) * 4
        for (let dx = 0; dx < k; dx++, i += 4) { r += img.data[i]; g += img.data[i + 1]; b += img.data[i + 2]; a += img.data[i + 3] }
      }
      const n = k * k, o = (y * w + x) * 4
      data[o] = Math.round(r / n); data[o + 1] = Math.round(g / n); data[o + 2] = Math.round(b / n); data[o + 3] = Math.round(a / n)
    }
  }
  return encodePng(w, h, data)
}

const summary = []
for (const demo of demos) {
  const folder = path.join(out, demo.slug)
  // A recording restored from today's cache, made by this same recorder, is kept as it is.
  if (process.env.KEEP_RECORDED === '1' && existsSync(path.join(folder, 'meta.json'))) {
    try {
      const kept = JSON.parse(readFileSync(path.join(folder, 'meta.json'), 'utf8'))
      if (!kept.error && kept.stage) {
        summary.push(`${demo.slug}: kept from today's cache`)
        console.log(summary.at(-1))
        continue
      }
    } catch {}
  }
  rmSync(folder, { recursive: true, force: true })
  mkdirSync(path.join(folder, 'ref'), { recursive: true })
  // The recorder asks for ANGLE on Metal (macOS). On the Linux runner WebGL2 then fails, the
  // glass never draws and the page keeps its CSS fallback look; SwiftShader gives it WebGL2.
  const browser = await launch(process.platform === 'darwin' ? {} : { flags: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] })
  try {
    await record(demo, folder, browser)
  } catch (e) {
    const error = String(e?.message ?? e).slice(0, 300)
    writeFileSync(path.join(folder, 'meta.json'), JSON.stringify({ slug: demo.slug, url: `${url}/docs/${demo.slug}`, error, touches: [] }, null, 2))
    summary.push(`${demo.slug}: FAILED ${error}`)
    console.log(summary.at(-1))
  } finally {
    await browser.close()
  }
}
writeFileSync(path.join(out, 'docs-summary.txt'), summary.join('\n') + '\n')

async function record(demo, folder, browser) {
  {
    const tab = await openTab(browser, { phone: PHONE, inject: [PRELUDE, GLTRACE, CLOCK] })
    await tab.send('Network.setBlockedURLs', { urls: ['*v.akalan.dev*', '*api.github.com*'] })
    await tab.send('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-color-scheme', value: scheme }] })
    const problems = []
    tab.on('Runtime.exceptionThrown', (e) => problems.push((e.exceptionDetails.exception?.description ?? e.exceptionDetails.text).slice(0, 200)))
    await tab.goto(`${url}/docs/${demo.slug}`)
    await tab.waitFor(`document.fonts.status === 'loaded'`)
    await sleep(1500)
    await tab.evaluate(`Promise.all([...document.fonts].map((f) => f.load().catch(() => {}))).then(() => document.fonts.ready).then(() => 1)`)
    const step = async (n) => {
      for (let i = 0; i < n; i++) await tab.evaluate(`__clock.frame(1, ${STEP_MS}).then(() => __rec.settle())`)
    }
    await step(Math.round(3200 / STEP_MS))
    await tab.evaluate(`(() => { const st = ${HERO}; if (st) st.scrollIntoView({ block: 'center', behavior: 'instant' }) })()`)
    await step(Math.round(1500 / STEP_MS))
    const hero = await stageBox(tab)
    if (!hero) throw new Error(`${demo.slug}: no hero stage on the page`)
    // A band of the screen in place of the stage: the page shows only the stage and the toasts.
    const band = demo.band ? { x: PHONE.width - demo.band.w, y: 0, w: demo.band.w, h: demo.band.h } : null
    if (band) {
      await tab.evaluate(`(() => { const st = document.createElement('style'); st.textContent = 'body * { visibility: hidden !important } .bg-stage, .bg-stage *, [data-slot=toast-region], [data-slot=toast-region] * { visibility: visible !important }'; document.head.appendChild(st) })()`)
      await step(Math.round(500 / STEP_MS))
    }
    const stage = band ?? hero
    // Without WebGL2 the docs show their CSS fallback, which is not the glass: no reference then.
    const glass = await tab.evaluate(`(() => { const g = document.createElement('canvas').getContext('webgl2'); return JSON.stringify({ webgl2: !!g, renderer: g ? String(g.getParameter(g.RENDERER)) : '', ready: document.querySelectorAll('[data-glass-ready]').length, hosts: document.querySelectorAll('[data-glass-host]').length }) })()`)
    console.log(`${demo.slug}: glass ${glass}`)
    const gl = JSON.parse(glass)
    if (gl.hosts > 0 && gl.ready === 0 && !gl.webgl2 && demo.lensOnly) throw new Error(`${demo.slug}: no WebGL2, so the docs lens cannot draw`)
    if (gl.hosts > 0 && gl.ready === 0 && !demo.lensOnly) throw new Error(`${demo.slug}: the docs glass did not draw (WebGL2 ${gl.webgl2 ? 'on' : 'off'}), only the CSS fallback`)

    // The steps laid on frames.
    const acts = []
    const touches = []
    let f = 3
    // Touches as fractions of the stage, or of the screen for a band.
    const frac = band
      ? (x, y) => [+(x / PHONE.width).toFixed(4), +(y / PHONE.height).toFixed(4)]
      : (x, y) => [+((x - stage.x) / stage.w).toFixed(4), +((y - stage.y) / stage.h).toFixed(4)]
    const pointOf = async (t) => {
      if (t.at) return [stage.x + stage.w * t.at[0], stage.y + stage.h * t.at[1]]
      const r = await boxOf(tab, t)
      if (!r) throw new Error(`${demo.slug}: nothing on the page for ${JSON.stringify(t)}`)
      return [r.x + r.w / 2, r.y + r.h / 2]
    }
    for (const [kind, a, b, c, d] of demo.steps) {
      if (kind === 'wait') f += Math.round(a / STEP_MS)
      else if (kind === 'tap') {
        const at = await pointOf(a)
        const fAt = f
        touches.push({ kind: 'tap', frame: fAt, at: frac(...at) })
        acts.push([f, () => tab.touch('touchStart', ...at)])
        acts.push([f + 3 * PER_60, () => tab.touch('touchEnd')])
        f += 4 * PER_60
      } else if (kind === 'drag') {
        const r = await boxOf(tab, a)
        if (!r) throw new Error(`${demo.slug}: nothing on the page for ${JSON.stringify(a)}`)
        const at = (k) => { const e = 1 - (1 - k) * (1 - k); return [r.x + r.w * (b[0] + (c[0] - b[0]) * e), r.y + r.h * (b[1] + (c[1] - b[1]) * e)] }
        touches.push({ kind: 'drag', frame: f, from: frac(...at(0)), to: frac(...at(1)), frames: (d + 1) * PER_60 })
        acts.push([f, () => tab.touch('touchStart', ...at(0))])
        for (let i = 1; i <= d; i++) acts.push([f + i * PER_60, () => tab.touch('touchMove', ...at(i / d))])
        acts.push([f + (d + 1) * PER_60, () => tab.touch('touchEnd')])
        f += (d + 2) * PER_60
      } else throw new Error(`${demo.slug}: unknown step "${kind}"`)
    }
    const total = demo.steps.length ? f + Math.round(demo.after / STEP_MS) : 3
    const box = { x: stage.x * PHONE.dpr, y: stage.y * PHONE.dpr, w: stage.w * PHONE.dpr, h: stage.h * PHONE.dpr }
    const trace = []
    await tab.evaluate('window.__glTrace ? __glTrace.take() : "[]"')
    for (let i = 0; i < total; i++) {
      for (const [at, act] of acts) {
        if (at !== i) continue
        await act()
        await tab.evaluate(`__rec.settle().then(() => __rec.settle())`)
      }
      await step(1)
      trace.push(`{"f":${i},"draws":${await tab.evaluate('window.__glTrace ? __glTrace.take() : "[]"')}}`)
      const png = Buffer.from((await tab.send('Page.captureScreenshot', { format: 'png', fromSurface: true, captureBeyondViewport: false })).data, 'base64')
      const img = decodePng(png)
      writeFileSync(path.join(folder, 'ref', `f${String(i).padStart(4, '0')}.png`), cropDown(img, box, MOTION_DOWN))
      if (i === 0) {
        writeFileSync(path.join(folder, 'ref', 'rest.png'), cropDown(img, box, SCALE_DOWN))
        writeFileSync(path.join(folder, 'ref_screen.png'), cropDown(img, { x: 0, y: 0, w: img.width, h: img.height }, SCALE_DOWN))
      }
    }
    const meta = { slug: demo.slug, url: `${url}/docs/${demo.slug}`, scheme, viewport: { w: PHONE.width, h: PHONE.height }, scale: PHONE.dpr / SCALE_DOWN, motion_scale: PHONE.dpr / MOTION_DOWN, fps: 1000 / STEP_MS, stage: { w: Math.round(stage.w), h: Math.round(stage.h), x: Math.round(stage.x), y: Math.round(stage.y) }, ...(band ? { band: demo.band, hero: { w: Math.round(hero.w), h: Math.round(hero.h), x: Math.round(hero.x), y: Math.round(hero.y) }, touch_space: 'screen' } : {}), touches, after: demo.after, frames: total, problems }
    writeFileSync(path.join(folder, 'meta.json'), JSON.stringify(meta, null, 2))
    writeFileSync(path.join(folder, 'ref', 'trace.jsonl'), trace.join('\n') + '\n')
    summary.push(`${demo.slug}: stage ${meta.stage.w}x${meta.stage.h}, ${total} frames, ${touches.length} touches${problems.length ? `, page errors ${problems.length}` : ''}`)
    console.log(summary.at(-1))
  }
}
