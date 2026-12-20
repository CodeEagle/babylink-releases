// The visual gate's demos: each liquidglass.onemorethink.dev docs page whose hero demo BabyLink's
// glass lab shows too, and the one motion recorded on both sides.
//
// A step is one of:
//   ['tap', target]        a touch down and up on the target's centre
//   ['drag', target, from, to, moves]   a touch dragged across the target; from/to are [x, y]
//                          fractions of the target's box
//   ['wait', ms]
// A target is { sel, text?, nth? } inside the docs page's hero stage, or { at: [fx, fy] }, a point
// of the stage as fractions of its box (a tap beside a popup closes it).
// The docs recording keeps where each touch fell as a fraction of the stage, and the app run
// touches the same place of a stage of the same size: a demo laid out differently shows up as a
// motion that never starts.
//
// `lensOnly`: the demo's glass draws only while it moves (Tabs' lens), so none is drawn at rest.
//
// A demo whose motion happens outside its stage (a toast stands at the top end of the screen) names
// a `band` instead: a box of the screen, { anchor: 'top-end', w, h } in CSS px, which both sides
// record in place of the stage. Its touches are kept as fractions of the screen (the stage stands
// in the middle of the screen on both sides), and on the docs page everything but the stage and
// the toasts is hidden, so the band shows only what the demo itself puts there.
const tap = (sel, extra = {}) => ['tap', { sel, ...extra }]
const outside = ['tap', { at: [0.07, 0.08] }]

export const DEMOS = [
  { slug: 'popover', steps: [tap('button'), ['wait', 1400], outside], after: 1800 },
  { slug: 'tabs', lensOnly: true, steps: [tap('[role=radio]', { text: 'Month' }), ['wait', 900], tap('[role=radio]', { text: 'Day' })], after: 1500 },
  { slug: 'menu', steps: [tap('button'), ['wait', 1400], outside], after: 1800 },
  { slug: 'dialog', steps: [tap('button'), ['wait', 1600], outside], after: 1800 },
  { slug: 'switch', steps: [tap('[role=switch]'), ['wait', 900], tap('[role=switch]')], after: 1200 },
  { slug: 'checkbox', steps: [tap('[role=checkbox]'), ['wait', 900], tap('[role=checkbox]')], after: 1200 },
  { slug: 'slider', steps: [['drag', { sel: '[role=group]' }, [0.42, 0.5], [0.85, 0.5], 24]], after: 1200 },
  { slug: 'button', steps: [tap('button')], after: 1500 },
  { slug: 'toast', band: { anchor: 'top-end', w: 372, h: 140 }, steps: [tap('button'), ['wait', 1500]], after: 1500 },
  { slug: 'badge', steps: [], after: 0 },
  { slug: 'card', steps: [], after: 0 },
  { slug: 'input', steps: [], after: 0 },
  { slug: 'accordion', steps: [], after: 0 },
]

// One frame of the docs recording: 1/60 s, or 1/120 s with MOTION_FPS=120 (ProMotion phones).
export const MOTION_FPS = Number(process.env.MOTION_FPS) === 120 ? 120 : 60
export const STEP_MS = 1000 / MOTION_FPS
/** Frames of the recording in one 1/60 s: touches and drags keep their timing at either rate. */
export const PER_60 = MOTION_FPS / 60

export const demosOf = (list) => {
  if (!list || list === 'all') return DEMOS
  return list.split(',').map((slug) => {
    const d = DEMOS.find((x) => x.slug === slug)
    if (!d) throw new Error(`no demo "${slug}" (one of: ${DEMOS.map((x) => x.slug).join(', ')})`)
    return d
  })
}
