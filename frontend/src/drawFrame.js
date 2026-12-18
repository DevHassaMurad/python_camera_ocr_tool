const MAX_WIDTH = 1600
const VEHICLE = '#ffffff'
const PLATE = '#f6c915'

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
export function drawFrame(canvas, image, { vehicles, plates }, filter = 'none') {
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
  ctx.filter = filter
  ctx.drawImage(image, 0, 0, width, height)
  ctx.filter = 'none'

  const outline = ([x1, y1, x2, y2], color, thickness) => {
    ctx.strokeStyle = color
    ctx.lineWidth = thickness * unit
    ctx.strokeRect(x1 * width, y1 * height, (x2 - x1) * width, (y2 - y1) * height)
  }

  for (const { box, type } of vehicles) {
    outline(box, VEHICLE, 1.5)
    label(ctx, type, box[0] * width, box[1] * height, 12 * unit, VEHICLE)
  }
  // Plates last, so vehicle boxes never cover them
  for (const { box, text } of plates) {
    outline(box, PLATE, 3)
    if (text) label(ctx, text, box[0] * width, box[1] * height - 3 * unit, 20 * unit, PLATE)
  }
}
