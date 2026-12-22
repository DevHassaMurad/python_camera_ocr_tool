const MAX_WIDTH = 1600
const VEHICLE = '#ffffff'
const PLATE = '#f6c915'
const COLORS = { waiting: '#ef7078', invalid: '#ef7078', scanning: '#f6c915', confirmed: '#45d483' }

function label(ctx, text, x, y, size, background) {
  ctx.font = `600 ${size}px "Segoe UI", system-ui, sans-serif`
  const width = ctx.measureText(text).width + size * 0.8
  const height = size * 1.5
  const left = Math.min(Math.max(x, 0), ctx.canvas.width - width)
  const top = Math.max(y - height, 0)
  ctx.fillStyle = background
  ctx.fillRect(left, top, width, height)
  ctx.fillStyle = '#14171a'
  ctx.textBaseline = 'middle'
  ctx.fillText(text, left + size * 0.4, top + height / 2)
}

/**
 * Draw a video, or a canvas, with its detections. Boxes are [x1, y1, x2, y2] as fractions of the frame.
 * filter: a canvas filter for the picture, such as 'grayscale(1)'.
 */
export function drawFrame(canvas, image, { vehicles, plates }, filter = 'none', zone = null, zoom = 1) {
  const sourceWidth = image.videoWidth ?? image.width
  const sourceHeight = image.videoHeight ?? image.height
  const width = Math.min(sourceWidth, MAX_WIDTH)
  const height = Math.round((sourceHeight * width) / sourceWidth)
  if (canvas.width !== width || canvas.height !== height) {
    canvas.width = width
    canvas.height = height
  }
  const ctx = canvas.getContext('2d')
  const unit = width / 1280
  ctx.fillStyle = '#050608'
  ctx.fillRect(0, 0, width, height)
  ctx.save()
  const magnification = Number.isFinite(zoom) && zoom >= 0.5 && zoom <= 3 ? zoom : 1
  ctx.translate(width / 2, height / 2)
  ctx.scale(magnification, magnification)
  ctx.translate(-width / 2, -height / 2)
  ctx.filter = filter
  ctx.drawImage(image, 0, 0, width, height)
  ctx.filter = 'none'

  const outline = ([x1, y1, x2, y2], color, thickness) => {
    ctx.strokeStyle = color
    ctx.lineWidth = thickness * unit
    ctx.strokeRect(x1 * width, y1 * height, (x2 - x1) * width, (y2 - y1) * height)
  }

  if (zone) {
    const [x1, y1, x2, y2] = zone
    ctx.fillStyle = '#65d9ed14'
    ctx.fillRect(x1 * width, y1 * height, (x2 - x1) * width, (y2 - y1) * height)
    ctx.setLineDash([10 * unit, 6 * unit])
    outline(zone, '#65d9ed', 2)
    ctx.setLineDash([])
    label(ctx, 'SCAN ZONE', x1 * width, y1 * height, 13 * unit, '#65d9ed')
  }
  const tracks = new Map(vehicles.map((v) => [v.track, v]))
  for (const { box, type, scanStatus } of vehicles) {
    const color = COLORS[scanStatus] ?? VEHICLE
    outline(box, color, 1.5)
    label(ctx, type, box[0] * width, box[1] * height, 12 * unit, color)
  }
  // Plates last, so vehicle boxes never cover them
  for (const { box, text, track, invalid } of plates) {
    const color = invalid ? COLORS.invalid : COLORS[tracks.get(track)?.scanStatus] ?? PLATE
    outline(box, color, 3)
    if (text) label(ctx, text, box[0] * width, box[1] * height - 3 * unit, 20 * unit, color)
  }
  ctx.restore()
}
