/**
 * Picture adjustments for difficult light. The server applies them before scanning
 * (scripts/adjust.py); this draws the same curve on screen. Keep both tone() functions identical.
 */
export const NEUTRAL = { brightness: 0, contrast: 0, shadows: 0, highlights: 0, auto: false }

export const PRESETS = [
  { name: 'Normal', hint: 'No adjustment', values: NEUTRAL },
  { name: 'Bright sun', hint: 'Pull back glare and washed-out plates',
    values: { brightness: -0.1, contrast: 0.15, shadows: 0.15, highlights: -0.7, auto: true } },
  { name: 'Shade', hint: 'Lift dark areas under bridges and trees',
    values: { brightness: 0.1, contrast: 0.05, shadows: 0.6, highlights: -0.1, auto: true } },
  { name: 'Dusk', hint: 'Brighten a dim picture without blowing out headlights',
    values: { brightness: 0.2, contrast: 0.15, shadows: 0.8, highlights: -0.4, auto: true } },
  { name: 'Haze', hint: 'Restore contrast in fog or a dirty lens',
    values: { brightness: -0.05, contrast: 0.4, shadows: 0, highlights: -0.2, auto: true } },
]

export const SLIDERS = [
  ['brightness', 'Brightness'],
  ['contrast', 'Contrast'],
  ['shadows', 'Shadows'],
  ['highlights', 'Highlights'],
]

export function tone(x, { brightness = 0, contrast = 0, shadows = 0, highlights = 0 }) {
  let y = x + shadows * 1.5 * x * (1 - x) ** 2 + highlights * 1.5 * x ** 2 * (1 - x) + brightness * 0.4
  y = (y - 0.5) * (1 + contrast) + 0.5
  return Math.min(1, Math.max(0, y))
}

export const isNeutral = (adjust) =>
  !adjust || (!adjust.auto && SLIDERS.every(([key]) => !adjust[key]))

const SVG = 'http://www.w3.org/2000/svg'

function filterHost() {
  let host = document.getElementById('adjust-filters')
  if (!host) {
    host = document.createElementNS(SVG, 'svg')
    host.id = 'adjust-filters'
    host.setAttribute('aria-hidden', 'true')
    host.style.cssText = 'position:absolute;width:0;height:0;overflow:hidden'
    document.body.append(host)
  }
  return host
}

/** A canvas filter showing a screen's adjustments, and its grayscale setting. */
export function canvasFilter(id, adjust, gray) {
  const parts = []
  const curve = SLIDERS.some(([key]) => adjust?.[key])
  const filterId = `adjust-${id}`
  let filter = document.getElementById(filterId)
  if (curve) {
    if (!filter) {
      filter = document.createElementNS(SVG, 'filter')
      filter.id = filterId
      filter.setAttribute('color-interpolation-filters', 'sRGB')
      const transfer = document.createElementNS(SVG, 'feComponentTransfer')
      for (const channel of ['R', 'G', 'B']) {
        const func = document.createElementNS(SVG, `feFunc${channel}`)
        func.setAttribute('type', 'table')
        transfer.append(func)
      }
      filter.append(transfer)
      filterHost().append(filter)
    }
    const table = Array.from({ length: 33 }, (_, i) => tone(i / 32, adjust).toFixed(4)).join(' ')
    filter.querySelectorAll('feFuncR, feFuncG, feFuncB').forEach((func) => func.setAttribute('tableValues', table))
    parts.push(`url(#${filterId})`)
  } else {
    filter?.remove()
  }
  // Auto is local contrast; a global contrast boost is the closest a canvas filter can show
  if (adjust?.auto) parts.push('contrast(1.12)')
  if (gray) parts.push('grayscale(1)')
  return parts.join(' ') || 'none'
}
