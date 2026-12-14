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
import { DEMOS, STEP_MS, demosOf } from './demos.mjs'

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
    const tab = await openTab(browser, { phone: PHONE, inject: [PRELUDE, CLOCK] })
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
    await step(90)
    const hero = await stageBox(tab)
    if (!hero) throw new Error(`${demo.slug}: no hero stage on the page`)
    // A band of the screen in place of the stage: the page shows only the stage and the toasts.
    const band = demo.band ? { x: PHONE.width - demo.band.w, y: 0, w: demo.band.w, h: demo.band.h } : null
    if (band) {
      await tab.evaluate(`(() => { const st = document.createElement('style'); st.textContent = 'body * { visibility: hidden !important } .bg-stage, .bg-stage *, [data-slot=toast-region], [data-slot=toast-region] * { visibility: visible !important }'; document.head.appendChild(st) })()`)
      await step(30)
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
        acts.push([f + 3, () => tab.touch('touchEnd')])
        f += 4
      } else if (kind === 'drag') {
        const r = await boxOf(tab, a)
        if (!r) throw new Error(`${demo.slug}: nothing on the page for ${JSON.stringify(a)}`)
        const at = (k) => { const e = 1 - (1 - k) * (1 - k); return [r.x + r.w * (b[0] + (c[0] - b[0]) * e), r.y + r.h * (b[1] + (c[1] - b[1]) * e)] }
        touches.push({ kind: 'drag', frame: f, from: frac(...at(0)), to: frac(...at(1)), frames: d + 1 })
        acts.push([f, () => tab.touch('touchStart', ...at(0))])
        for (let i = 1; i <= d; i++) acts.push([f + i, () => tab.touch('touchMove', ...at(i / d))])
        acts.push([f + d + 1, () => tab.touch('touchEnd')])
        f += d + 2
      } else throw new Error(`${demo.slug}: unknown step "${kind}"`)
    }
    const total = demo.steps.length ? f + Math.round(demo.after / STEP_MS) : 3
    const box = { x: stage.x * PHONE.dpr, y: stage.y * PHONE.dpr, w: stage.w * PHONE.dpr, h: stage.h * PHONE.dpr }
    for (let i = 0; i < total; i++) {
      for (const [at, act] of acts) {
        if (at !== i) continue
        await act()
        await tab.evaluate(`__rec.settle().then(() => __rec.settle())`)
      }
      await step(1)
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
    summary.push(`${demo.slug}: stage ${meta.stage.w}x${meta.stage.h}, ${total} frames, ${touches.length} touches${problems.length ? `, page errors ${problems.length}` : ''}`)
    console.log(summary.at(-1))
  }
}
